"""Расписание и пошаговые битвы поселений."""

import random
from datetime import timedelta
from itertools import zip_longest

from django.db import transaction
from django.db.models import Count, F, Q
from django.utils import timezone

from .models import (
    BattleEvent, BattleFighter, Gear, PlayerProfile, Profession, Settlement,
    SettlementBattle, Tournament, TournamentSchedule,
)
from .services import GameRuleError, _award_xp, _reward_from_treasury, settlement_progress

INTERVAL = timedelta(days=15)
TURN_LIMIT = timedelta(hours=1)


def lock_clock():
    # SQLite не поддерживает SELECT FOR UPDATE; запись сериализует обработчики и там.
    TournamentSchedule.objects.filter(pk=1).update(next_at=F("next_at"))
    return TournamentSchedule.objects.select_for_update().get(pk=1)


def _name(user):
    return (user.first_name or user.username)[:60]


def _event(battle, text, at):
    BattleEvent.objects.create(battle=battle, message=text, created_at=at)


def _alive(battle):
    return list(
        battle.fighters.select_related("user", "user__player_profile")
        .filter(user__player_profile__health__gt=0).order_by("position")
    )


def _finish(battle, winner, at):
    from .health import maybe_contract_disease

    battle.finished_at = at
    battle.winner = winner
    battle.save(update_fields=("finished_at", "winner"))
    if winner:
        Settlement.objects.filter(pk=winner.pk).update(project_discounts=F("project_discounts") + 1)
        winner = Settlement.objects.select_for_update().get(pk=winner.pk)
    for fighter in battle.fighters.select_related("user").order_by("user_id"):
        profile = PlayerProfile.objects.select_for_update().get(user=fighter.user)
        if winner and fighter.settlement_id == winner.pk:
            _award_xp(profile, 50, Profession.WARRIOR, is_action=False)
            _reward_from_treasury(winner, profile.user_id, 50)
        if profile.active_battle_health_bonus:
            profile.active_battle_health_bonus = 0
            profile.health = min(profile.health, profile.max_health)
            profile.save(update_fields=("active_battle_health_bonus", "health"))
        maybe_contract_disease(profile)
    _event(battle, f"Победило поселение «{winner.name}»." if winner else "Битва закончилась ничьей.", at)


def _advance_turn(battle, at):
    alive = _alive(battle)
    if not alive:
        _finish(battle, None, at)
        return
    sides = {fighter.settlement_id for fighter in alive}
    if len(sides) == 1:
        _finish(battle, Settlement.objects.get(pk=next(iter(sides))), at)
        return
    next_fighter = next((fighter for fighter in alive if fighter.position > battle.turn_position), alive[0])
    battle.turn_position = next_fighter.position
    battle.turn_started_at = at
    battle.save(update_fields=("turn_position", "turn_started_at", "skipped_turns"))


def _advance_battles(until):
    for battle in SettlementBattle.objects.select_for_update().filter(finished_at__isnull=True).order_by("pk"):
        while battle.finished_at is None and battle.turn_started_at + TURN_LIMIT <= until:
            deadline = battle.turn_started_at + TURN_LIMIT
            alive = _alive(battle)
            current = next((fighter for fighter in alive if fighter.position == battle.turn_position), None)
            if not current:
                _advance_turn(battle, deadline)
                continue
            battle.skipped_turns += 1
            _event(battle, f"{_name(current.user)} пропускает ход.", deadline)
            if battle.skipped_turns >= len(alive):
                _finish(battle, None, deadline)
            else:
                _advance_turn(battle, deadline)


def _can_rematch(first, second, before):
    pair = (
        SettlementBattle.objects.filter(finished_at__isnull=False, tournament__starts_at__lt=before)
        .filter(Q(first=first, second=second) | Q(first=second, second=first))
        .order_by("-tournament__starts_at").first()
    )
    if pair is None:
        return True
    after = pair.tournament.starts_at
    for own, opponent in ((first, second), (second, first)):
        count = (
            SettlementBattle.objects.filter(
                finished_at__isnull=False, tournament__starts_at__gt=after,
                tournament__starts_at__lt=before,
            )
            .filter(Q(first=own) | Q(second=own))
            .exclude(Q(first=opponent) | Q(second=opponent)).count()
        )
        if count < 2:
            return False
    return True


def _start_tournament(at):
    tournament = Tournament.objects.create(starts_at=at)
    occupied = SettlementBattle.objects.filter(finished_at__isnull=True)
    busy_ids = set(occupied.values_list("first_id", flat=True)) | set(occupied.values_list("second_id", flat=True))
    profiles = PlayerProfile.objects.select_for_update().filter(health__gt=0).filter(
        Q(profession=Profession.WARRIOR) | Q(second_profession=Profession.WARRIOR) | Q(third_profession=Profession.WARRIOR)
    ).exclude(settlement_id__in=busy_ids).select_related("user").order_by("user_id")
    teams = {}
    for profile in profiles:
        teams.setdefault(profile.settlement_id, []).append(profile)
    settlements = {
        row.pk: row for row in Settlement.objects.filter(pk__in=teams).annotate(
            completed=Count("projects", filter=Q(projects__completed_at__isnull=False))
        )
    }
    candidates = []
    ids = sorted(settlements)
    for index, first_id in enumerate(ids):
        for second_id in ids[index + 1:]:
            first, second = settlements[first_id], settlements[second_id]
            if _can_rematch(first, second, at):
                difference = abs(settlement_progress(first.completed)["level"] - settlement_progress(second.completed)["level"])
                candidates.append((difference, first_id, second_id))
    paired = set()
    for _, first_id, second_id in sorted(candidates):
        if first_id in paired or second_id in paired:
            continue
        paired.update((first_id, second_id))
        battle = SettlementBattle.objects.create(
            tournament=tournament, first_id=first_id, second_id=second_id, turn_started_at=at,
        )
        fighters = []
        for first, second in zip_longest(teams[first_id], teams[second_id]):
            for profile in (first, second):
                if profile is None:
                    continue
                warrior_level = profile.profession_level(Profession.WARRIOR)
                from .gear import consume_equipped_gear
                sword_bonus = consume_equipped_gear(profile.user, Gear.Slot.SWORD)
                armor_bonus = consume_equipped_gear(profile.user, Gear.Slot.ARMOR)
                base_min, base_max = (3, 13) if warrior_level >= 25 else (1, 10)
                potion = 2 if profile.battle_potion_ready else 0
                level_bonus = warrior_level - 1
                fighters.append(BattleFighter(
                    battle=battle, user=profile.user, settlement_id=profile.settlement_id,
                    position=len(fighters), attack_min=base_min + level_bonus + potion + profile.next_battle_attack_bonus + sword_bonus,
                    attack_max=base_max + level_bonus + potion + profile.next_battle_attack_bonus + sword_bonus,
                    strength_bonus_tenths=profile.strength_training,
                    defense=(1 if profile.equipment_ready else 0) + armor_bonus,
                ))
                profile.equipment_ready = False
                profile.battle_potion_ready = False
                profile.active_battle_health_bonus = profile.next_battle_health_bonus
                profile.health += profile.next_battle_health_bonus
                profile.next_battle_health_bonus = 0
                profile.next_battle_attack_bonus = 0
                profile.save(update_fields=(
                    "equipment_ready", "battle_potion_ready", "health", "active_battle_health_bonus",
                    "next_battle_health_bonus", "next_battle_attack_bonus",
                ))
        BattleFighter.objects.bulk_create(fighters)
        _event(battle, "Битва началась. На каждый ход даётся один час.", at)


def process_competitions(now=None):
    """Догоняет расписание и пропущенные ходы при обращениях к приложению."""
    now = now or timezone.now()
    schedule = TournamentSchedule.objects.get(pk=1)
    if schedule.next_at > now and not SettlementBattle.objects.filter(
        finished_at__isnull=True, turn_started_at__lte=now - TURN_LIMIT,
    ).exists():
        return
    with transaction.atomic():
        schedule = lock_clock()
        while schedule.next_at <= now:
            _advance_battles(schedule.next_at)
            _start_tournament(schedule.next_at)
            schedule.next_at += INTERVAL
            schedule.save(update_fields=("next_at",))
        _advance_battles(now)


@transaction.atomic
def strike(user, battle_id, target_id):
    if type(battle_id) is not int or type(target_id) is not int:
        raise GameRuleError("Выберите битву и цель.")
    lock_clock()
    now = timezone.now()
    _advance_battles(now)
    battle = SettlementBattle.objects.select_for_update().filter(pk=battle_id).first()
    if battle is None or battle.finished_at:
        raise GameRuleError("Битва не найдена или уже завершена.")
    alive = _alive(battle)
    attacker = next((item for item in alive if item.position == battle.turn_position and item.user_id == user.pk), None)
    target = next((item for item in alive if item.user_id == target_id), None)
    if attacker is None:
        raise GameRuleError("Сейчас не ваш ход.")
    if target is None or target.settlement_id == attacker.settlement_id:
        raise GameRuleError("Выберите живого воина другого поселения.")
    profile = PlayerProfile.objects.select_for_update().get(user_id=target.user_id)
    roll = random.randint(attacker.attack_min, attacker.attack_max)
    damage = max(1, roll + (attacker.strength_bonus_tenths + 5) // 10 - target.defense)
    profile.health = max(0, profile.health - damage)
    profile.save(update_fields=("health",))
    battle.skipped_turns = 0
    _event(battle, f"{_name(attacker.user)} наносит {_name(target.user)} урон {damage} (бросок {roll}).", now)
    _advance_turn(battle, now)
    return f"Нанесено {damage} урона."


def battle_state(user):
    profile = user.player_profile
    battle = (
        SettlementBattle.objects.filter(Q(first_id=profile.settlement_id) | Q(second_id=profile.settlement_id))
        .select_related("first", "second", "winner", "tournament")
        .order_by("-tournament__starts_at").first()
    )
    state = {"next_at": TournamentSchedule.objects.get(pk=1).next_at.isoformat(), "battle": None}
    if battle is None:
        return state
    fighters = list(battle.fighters.select_related("user", "user__player_profile", "settlement").order_by("position"))
    state["battle"] = {
        "id": battle.pk, "first": battle.first.name, "second": battle.second.name,
        "winner": battle.winner.name if battle.winner else None,
        "finished": battle.finished_at is not None,
        "deadline": (battle.turn_started_at + TURN_LIMIT).isoformat(),
        "current_user_id": next((item.user_id for item in fighters if item.position == battle.turn_position), None),
        "fighters": [{
            "user_id": item.user_id, "name": _name(item.user), "settlement_id": item.settlement_id,
            "health": item.user.player_profile.health, "max_health": item.user.player_profile.max_health,
            "attack_min": item.attack_min + item.strength_bonus_tenths / 10,
            "attack_max": item.attack_max + item.strength_bonus_tenths / 10,
        } for item in fighters],
        "events": list(battle.events.order_by("-id").values_list("message", flat=True)[:30]),
    }
    return state
