const CART_KEY = 'blockmine_cart';
const CURRENCY_KEY = 'blockmine_currency';
const MARKET_KEY = 'blockmine_marketplace';
const DEFAULT_MARKET_ITEMS = [
  { id: 'seller-1', seller: 'PixelNomad', game: 'PixelCraft Pro', platform: 'Steam', price: 1290, rating: 4.9, status: 'Лимит 3 ключа' },
  { id: 'seller-2', seller: 'QuestDrop', game: 'Emerald Horizon', platform: 'Epic', price: 1870, rating: 4.8, status: 'Доступен сейчас' },
  { id: 'seller-3', seller: 'BlockTrader', game: 'PixelPass Deluxe', platform: 'Steam', price: 740, rating: 5.0, status: 'Гарантия 24ч' },
];
const CURRENCY_RATES = {
  RUB: 1,
  KZT: 5.6,
  USD: 0.012,
};

function getCart() {
  try {
    const raw = localStorage.getItem(CART_KEY);
    const items = raw ? JSON.parse(raw) : [];
    return Array.isArray(items) ? items : [];
  } catch (error) {
    return [];
  }
}

function saveCart(items) {
  localStorage.setItem(CART_KEY, JSON.stringify(items));
}

function getCurrency() {
  const currency = localStorage.getItem(CURRENCY_KEY);
  return currency && CURRENCY_RATES[currency] ? currency : 'RUB';
}

function saveCurrency(currency) {
  localStorage.setItem(CURRENCY_KEY, currency);
}

function formatPrice(value, currency = getCurrency()) {
  const numericValue = Number(value) || 0;
  const converted = numericValue * (CURRENCY_RATES[currency] || 1);

  const formatter = new Intl.NumberFormat('ru-RU', {
    style: 'currency',
    currency,
    minimumFractionDigits: currency === 'USD' ? 2 : 0,
    maximumFractionDigits: currency === 'USD' ? 2 : 0,
  });

  return formatter.format(converted);
}

function syncCurrencySelector() {
  const selector = document.querySelector('[data-currency-switcher]');
  if (!selector) return;
  selector.value = getCurrency();
}

function updateDisplayedPrices() {
  const currency = getCurrency();
  document.querySelectorAll('.price, .total').forEach((node) => {
    const basePrice = Number(node.dataset.basePrice || (node.textContent.match(/\d[\d\s.,]*/) || [0])[0].replace(/\s/g, '').replace(',', '.'));
    if (!Number.isFinite(basePrice)) return;
    node.dataset.basePrice = String(basePrice);
    node.textContent = formatPrice(basePrice, currency);
  });
}

function getMarketplaceItems() {
  try {
    const raw = localStorage.getItem(MARKET_KEY);
    const items = raw ? JSON.parse(raw) : DEFAULT_MARKET_ITEMS;
    return Array.isArray(items) && items.length ? items : DEFAULT_MARKET_ITEMS;
  } catch (error) {
    return DEFAULT_MARKET_ITEMS;
  }
}

function saveMarketplaceItems(items) {
  localStorage.setItem(MARKET_KEY, JSON.stringify(items));
}

function renderMarketplace() {
  const list = document.querySelector('[data-marketplace-list]');
  const form = document.querySelector('[data-marketplace-form]');
  if (!list) return;

  const items = getMarketplaceItems();
  list.innerHTML = items.map((item) => `
    <article class="market-card">
      <div class="market-card-head">
        <div>
          <div class="market-tag">${item.platform}</div>
          <h3>${item.game}</h3>
        </div>
        <span class="market-rating">★ ${item.rating}</span>
      </div>
      <div class="market-meta">
        <span>${item.seller}</span>
        <span>${item.status}</span>
      </div>
      <div class="market-price">${formatPrice(item.price, getCurrency())}</div>
      <button class="btn btn-primary market-btn" type="button">Купить у ${item.seller}</button>
    </article>
  `).join('');

  if (form) {
    form.addEventListener('submit', (event) => {
      event.preventDefault();
      const formData = new FormData(form);
      const game = String(formData.get('game') || '').trim();
      const platform = String(formData.get('platform') || '').trim();
      const price = Number(formData.get('price') || 0);
      const seller = String(formData.get('seller') || '').trim();

      if (!game || !platform || !seller || !Number.isFinite(price) || price <= 0) {
        showToast('Заполните все поля корректно');
        return;
      }

      const nextItem = {
        id: `seller-${Date.now()}`,
        seller,
        game,
        platform,
        price,
        rating: 4.8,
        status: 'Новый продавец',
      };

      const updated = [nextItem, ...getMarketplaceItems()].slice(0, 6);
      saveMarketplaceItems(updated);
      renderMarketplace();
      form.reset();
      showToast('Объявление добавлено');
    });
  }
}

function updateCartCount() {
  const cart = getCart();
  const total = cart.reduce((sum, item) => sum + Number(item.qty || 0), 0);
  document.querySelectorAll('[data-cart-count]').forEach((node) => {
    node.textContent = total;
  });
}

function showToast(message) {
  const toast = document.getElementById('toast');
  if (!toast) return;
  toast.textContent = message;
  toast.classList.add('show');
  clearTimeout(showToast.timer);
  showToast.timer = setTimeout(() => toast.classList.remove('show'), 1800);
}

function addToCart(productId, productName, price) {
  const cart = getCart();
  const existing = cart.find((item) => item.id === productId);

  if (existing) {
    existing.qty += 1;
  } else {
    cart.push({ id: productId, name: productName, price: Number(price), qty: 1 });
  }

  saveCart(cart);
  updateCartCount();
  showToast(`${productName} добавлен в корзину`);
}

function attachProductButtons() {
  document.querySelectorAll('[data-product-id]').forEach((button) => {
    button.addEventListener('click', () => {
      const productId = button.dataset.productId;
      const productName = button.dataset.productName;
      const price = button.dataset.productPrice;
      addToCart(productId, productName, price);
    });
  });
}

function renderCatalog() {
  const input = document.querySelector('#catalogSearch');
  const filterButtons = document.querySelectorAll('[data-filter]');
  const cards = document.querySelectorAll('[data-product-card]');
  if (!input || !cards.length) return;

  let activeFilter = 'all';

  const applyFilter = () => {
    const term = input.value.trim().toLowerCase();
    cards.forEach((card) => {
      const matchCategory = activeFilter === 'all' || card.dataset.category === activeFilter;
      const text = card.dataset.productName.toLowerCase() + ' ' + card.dataset.tags.toLowerCase();
      const matchSearch = !term || text.includes(term);
      card.style.display = matchCategory && matchSearch ? '' : 'none';
    });
  };

  filterButtons.forEach((button) => {
    button.addEventListener('click', () => {
      activeFilter = button.dataset.filter;
      filterButtons.forEach((item) => item.classList.toggle('active', item === button));
      applyFilter();
    });
  });

  input.addEventListener('input', applyFilter);
}

function renderCartPage() {
  const cartTable = document.querySelector('[data-cart-table]');
  const cartSummary = document.querySelector('[data-cart-summary]');
  if (!cartTable || !cartSummary) return;

  const cart = getCart();
  const currency = getCurrency();

  if (!cart.length) {
    cartTable.innerHTML = `
      <tbody>
        <tr>
          <td colspan="4">
            <div class="empty-state">Корзина пуста. Выбирайте ключи и подписки для новых приключений.</div>
          </td>
        </tr>
      </tbody>`;
    cartSummary.innerHTML = `
      <div class="summary-row"><span>Итого</span><span>${formatPrice(0, currency)}</span></div>
      <button class="btn btn-primary" style="width:100%;margin-top:18px;">Перейти к оплате</button>
    `;
    return;
  }

  const total = cart.reduce((sum, item) => sum + item.price * item.qty, 0);

  cartTable.innerHTML = `
    <thead>
      <tr>
        <th>Товар</th>
        <th>Цена</th>
        <th>Кол-во</th>
        <th>Сумма</th>
      </tr>
    </thead>
    <tbody>
      ${cart.map((item) => `
        <tr>
          <td>${item.name}</td>
          <td>${formatPrice(item.price, currency)}</td>
          <td><span class="qty-badge">${item.qty}</span></td>
          <td>${formatPrice(item.price * item.qty, currency)}</td>
        </tr>
      `).join('')}
    </tbody>
  `;

  cartSummary.innerHTML = `
    <div class="summary-row"><span>Товары</span><span>${formatPrice(total, currency)}</span></div>
    <div class="summary-row"><span>Скидка</span><span>${formatPrice(0, currency)}</span></div>
    <div class="summary-row total"><span>Итого</span><span>${formatPrice(total, currency)}</span></div>
    <button class="btn btn-primary" style="width:100%;margin-top:18px;">Оплатить заказ</button>
  `;
}

function toggleFaq() {
  document.querySelectorAll('.faq-item').forEach((item) => {
    const button = item.querySelector('.faq-question');
    if (!button) return;
    button.addEventListener('click', () => {
      const isActive = item.classList.contains('active');
      document.querySelectorAll('.faq-item').forEach((faq) => faq.classList.remove('active'));
      if (!isActive) item.classList.add('active');
    });
  });
}

function initCurrencySwitcher() {
  const selector = document.querySelector('[data-currency-switcher]');
  if (!selector) return;

  selector.addEventListener('change', (event) => {
    const nextCurrency = event.target.value;
    saveCurrency(nextCurrency);
    updateDisplayedPrices();
    renderCartPage();
  });
}

document.addEventListener('DOMContentLoaded', () => {
  syncCurrencySelector();
  updateDisplayedPrices();
  renderMarketplace();
  updateCartCount();
  attachProductButtons();
  renderCatalog();
  renderCartPage();
  toggleFaq();
  initCurrencySwitcher();
});
