const testPrices = new URLSearchParams(location.search).get('test') === '1'
  ? fetch('/digital/prices', {cache:'no-store'}).then(r => r.ok ? r.json() : {}).catch(() => ({}))
  : fetch('/digital/live/offer', {cache:'no-store'}).then(r => r.ok ? r.json() : {}).catch(() => ({}));
const sandbox = new URLSearchParams(location.search).get('test') === '1';
const grid = document.getElementById('artGrid');
const emptyState = document.getElementById('emptyState');
const count = document.getElementById('collectionCount');
const dialog = document.getElementById('artDialog');
const featuredArtwork = document.getElementById('featuredArtwork');
let artwork = [];
const collectionExhibitions = {
  AfroNova: {
    title: '<span>Afro</span><br>Nova',
    intro: 'A world of future royalty, celestial color, ancestral memory, and unapologetic Black imagination.',
    quote: '“The future is not a place we wait for—it is a world we crown ourselves inside.”',
    first: 'AfroNova places Black identity at the center of imagined futures: luminous, regal, rooted, and expansive.',
    second: 'These works move between portraiture, mythology, and the cosmos—each one carrying a private sense of power.',
    heading: 'AfroNova exhibition',
  },
  'Quiet Nova': {
    title: '<span>Quiet</span><br>Nova',
    intro: 'Interior light, presence, tenderness, and the quiet worlds that exist beneath the noise.',
    quote: '“Stillness is not absence. It is the space where a life becomes visible.”',
    first: 'Quiet Nova honors the emotional weight of an unguarded moment, a familiar room, or a gaze held long enough to be felt.',
    second: 'The collection leaves room for softness, detail, and the kind of strength that does not need to announce itself.',
    heading: 'Quiet Nova exhibition',
  },
  GraffitiX: {
    title: '<span>Graffiti</span><br>X',
    intro: 'Raw color, street rhythm, symbolic marks, and a visual language that refuses to stay inside the lines.',
    quote: '“A mark becomes a message when it carries the pressure of the hand that made it.”',
    first: 'GraffitiX is built from collision: gesture, portraiture, scratched surfaces, paint, symbols, and the memory of a city wall.',
    second: 'Every work keeps the figure emotionally present while the surrounding marks make noise, record history, and leave a trace.',
    heading: 'GraffitiX exhibition',
  },
};
const requestedCollection = new URLSearchParams(window.location.search).get('collection');
let selected = Object.prototype.hasOwnProperty.call(collectionExhibitions, requestedCollection) ? requestedCollection : 'all';
let gallerySettings = {};
let dialogItems = [];
let dialogIndex = 0;
const galleryEditorRequested = new URLSearchParams(window.location.search).get('edit') === '1';
const PAGE_SIZE = 12;
let shownArtworkCount = PAGE_SIZE;
const savedArtworkStorageKey = 'blackCanvasSavedArtworkIds';
let savedArtworkIds = new Set();
try {
  savedArtworkIds = new Set(JSON.parse(window.localStorage.getItem(savedArtworkStorageKey) || '[]').map(Number));
} catch { savedArtworkIds = new Set(); }

const escapeHtml = (value = '') => String(value).replace(/[&<>'\"]/g, (character) => ({'&':'&amp;','<':'&lt;','>':'&gt;',"'":'&#39;','"':'&quot;'}[character]));
const frameClass = (collection = '') => `frame-${collection.toLowerCase().replace(/[^a-z0-9]+/g, '-') || 'black-canvas'}`;
const money = (value) => new Intl.NumberFormat('en-US', {style:'currency', currency:'USD', maximumFractionDigits:0}).format(value);
const artworkMedium = (value) => {
  const medium = (value || '').trim();
  return /^(digital|digtial)$/i.test(medium) ? 'Digital' : medium;
};

function applyExhibition() {
  const exhibition = collectionExhibitions[selected];
  document.body.classList.remove('collection-afronova', 'collection-quiet-nova', 'collection-graffitix');
  if (!exhibition) {
    document.getElementById('heroKicker').innerHTML = `CURRENT EXHIBITION · <span id="year">${new Date().getFullYear()}</span>`;
    document.getElementById('heroTitle').innerHTML = '<span>Black</span><br>Canvas';
    document.getElementById('galleryIntro').textContent = 'A living archive of color, story, texture, and Black imagination.';
    document.getElementById('statementQuote').textContent = '“Every work begins with a feeling—then becomes a world you can stand inside.”';
    document.getElementById('statementFirst').textContent = 'Black Canvas brings together imagined futures, ancestral memory, quiet interior worlds, and the raw language of the street.';
    document.getElementById('statementSecond').textContent = 'Each collection carries its own visual rhythm while remaining part of one evolving creative archive.';
    document.getElementById('collectionKicker').textContent = 'SELECTED WORKS';
    document.getElementById('collectionHeading').textContent = 'The gallery wall';
    return;
  }
  document.body.classList.add(`collection-${selected.toLowerCase().replace(/[^a-z0-9]+/g, '-')}`);
  document.getElementById('heroKicker').innerHTML = `COLLECTION EXHIBITION · <span id="year">${new Date().getFullYear()}</span>`;
  document.getElementById('heroTitle').innerHTML = exhibition.title;
  document.getElementById('galleryIntro').textContent = exhibition.intro;
  document.getElementById('statementQuote').textContent = exhibition.quote;
  document.getElementById('statementFirst').textContent = exhibition.first;
  document.getElementById('statementSecond').textContent = exhibition.second;
  document.getElementById('collectionKicker').textContent = 'SELECTED COLLECTION';
  document.getElementById('collectionHeading').textContent = exhibition.heading;
}

function visibleArtwork() {
  if (selected === 'favorites') return artwork.filter((item) => savedArtworkIds.has(Number(item.id)));
  if (selected === 'available') return artwork.filter((item) => ['Ready to list', 'Listed'].includes(item.sale_status));
  if (selected === 'sold') return artwork.filter((item) => item.sale_status === 'Sold');
  if (selected === 'archive') return artwork.filter((item) => !['Ready to list', 'Listed'].includes(item.sale_status));
  return artwork.filter((item) => selected === 'all' || item.collection === selected);
}

function saveFavoriteIds() {
  window.localStorage.setItem(savedArtworkStorageKey, JSON.stringify([...savedArtworkIds]));
  document.getElementById('savedWorksFilter').textContent = savedArtworkIds.size
    ? `Saved works (${savedArtworkIds.size})`
    : 'Saved works';
}

function toggleSavedArtwork(artworkId) {
  const id = Number(artworkId);
  if (savedArtworkIds.has(id)) savedArtworkIds.delete(id);
  else savedArtworkIds.add(id);
  saveFavoriteIds();
  render();
}

function publicArtworkStatus(item) {
  if (['Ready to list', 'Listed'].includes(item.sale_status)) return 'Available to collect';
  if (item.sale_status === 'Sold') return 'Collected';
  if (item.sale_status === 'Not for sale') return 'Not for sale';
  return 'In the studio';
}

function render() {
  const items = visibleArtwork();
  const displayedItems = items.slice(0, shownArtworkCount);
  count.textContent = displayedItems.length === items.length
    ? `${items.length} ${items.length === 1 ? 'work' : 'works'} on view`
    : `${displayedItems.length} of ${items.length} works on view`;
  grid.innerHTML = displayedItems.map((item, index) => {
    const extra = [artworkMedium(item.medium), item.dimensions].filter(Boolean).join(' · ') || item.collection;
    const status = publicArtworkStatus(item);
    const responsiveImage = `${item.url}?width=480 480w, ${item.url}?width=800 800w, ${item.url}?width=1200 1200w`;
    const saved = savedArtworkIds.has(Number(item.id));
    return `<article class="art-card ${frameClass(item.collection)} position-${index % 7}">
      <button class="art-open" type="button" data-artwork-id="${item.id}" aria-label="Open ${escapeHtml(item.title || 'artwork')}">
      <span class="frame-shell"><span class="art-image"><img src="${item.url}?width=800" srcset="${responsiveImage}" sizes="(max-width: 720px) 90vw, (max-width: 960px) 45vw, 32vw" alt="${escapeHtml(item.title || 'Black Canvas artwork')}" loading="lazy"></span></span>
      <span class="art-copy"><span class="work-number">${String(index + 1).padStart(2, '0')}</span><span class="placard-body"><small>${escapeHtml(item.collection || 'Black Canvas')}</small><strong>${escapeHtml(item.title || 'Untitled work')}</strong><em>${escapeHtml(extra)}</em><span class="placard-status">${status}</span></span></span>
      </button>
      <button class="save-favorite ${saved ? 'saved' : ''}" type="button" data-save-artwork-id="${item.id}" aria-label="${saved ? 'Remove' : 'Save'} ${escapeHtml(item.title || 'artwork')}">${saved ? '♥' : '♡'}</button>
    </article>`;
  }).join('');
  emptyState.hidden = items.length !== 0;
  const loadMore = document.getElementById('loadMoreArt');
  const remaining = items.length - displayedItems.length;
  loadMore.hidden = remaining <= 0;
  loadMore.textContent = `Show ${Math.min(PAGE_SIZE, remaining)} more ${remaining === 1 ? 'work' : 'artworks'}`;
}

function dailySpotlight(items) {
  if (!items.length) return null;
  const favorites = items.filter((item) => item.favorite);
  const choices = favorites.length ? favorites : items;
  const start = new Date(new Date().getFullYear(), 0, 0);
  const day = Math.floor((new Date() - start) / 86400000);
  return choices[day % choices.length];
}

function setFeatured(item) {
  if (!item) return;
  featuredArtwork.disabled = false;
  featuredArtwork.dataset.artworkId = item.id;
  document.getElementById('featuredImage').src = `${item.url}?width=1200`;
  document.getElementById('featuredImage').alt = item.title || 'Featured Black Canvas artwork';
  document.getElementById('featuredTitle').textContent = item.title || 'Untitled work';
  document.getElementById('featuredMeta').textContent = [item.collection, artworkMedium(item.medium), item.dimensions].filter(Boolean).join(' · ');
}

function showArtwork(id, items = visibleArtwork()) {
  id = Number(id);
  if (!items.some((item) => item.id === id)) items = artwork;
  const index = items.findIndex((item) => item.id === id);
  const item = items[index];
  if (!item) return;
  dialogItems = items;
  dialogIndex = index;
  document.getElementById('dialogImage').src = `${item.url}?width=1600`;
  document.getElementById('dialogImage').alt = item.title || 'Black Canvas artwork';
  document.getElementById('dialogCollection').textContent = item.collection || 'Black Canvas';
  document.getElementById('dialogTitle').textContent = item.title || 'Untitled work';
  document.getElementById('dialogDescription').textContent = item.notes || 'A selected work from the Black Canvas collection.';
  document.getElementById('dialogPosition').textContent = `${String(dialogIndex + 1).padStart(2, '0')} / ${String(items.length).padStart(2, '0')}`;
  document.getElementById('previousArtwork').hidden = items.length < 2;
  document.getElementById('nextArtwork').hidden = items.length < 2;
  document.getElementById('dialogTags').innerHTML = String(item.tags || '').split(',').map((tag) => tag.trim()).filter(Boolean).slice(0, 7).map((tag) => `<span>${escapeHtml(tag)}</span>`).join('');
  document.getElementById('dialogMedium').textContent = artworkMedium(item.medium) || 'Original artwork';
  document.getElementById('dialogDimensions').textContent = item.dimensions || 'Details available soon';
  document.getElementById('dialogAvailability').textContent = publicArtworkStatus(item);
  const priceRow = document.getElementById('dialogPriceRow');
  priceRow.hidden = !(Number(item.price) > 0 && ['Ready to list', 'Listed'].includes(item.sale_status));
  document.getElementById('dialogPrice').textContent = Number(item.price) > 0 ? money(item.price) : 'Inquire';
  const shopLink = document.getElementById('dialogShopLink');
  document.getElementById('testCheckout')?.remove();
  if (testPrices) {
    const form = document.createElement('form');
    form.id = 'testCheckout';
    form.method = 'post';
    form.action = (sandbox ? '/digital/checkout/' : '/digital/live/checkout/') + item.id;
    shopLink.before(form);
    testPrices.then(prices => {
      if (!form.isConnected) return;
      if (!sandbox && Number(item.id) === 443 && prices.receipt) {
        const receipt = document.createElement('a');
        receipt.href = prices.receipt;
        receipt.className = 'outline';
        receipt.textContent = 'Download your purchase';
        form.append(receipt);
        return;
      }
      if (!prices[item.id]) return;
      if (!sandbox) {
        const terms = document.createElement('p');
        terms.textContent = 'Personal-use JPEG · Download in this browser within 24 hours of payment.';
        form.append(terms);
      }
      const button = document.createElement('button');
      button.className = 'outline';
      button.name = 'expected';
      button.value = prices[item.id];
      button.textContent = (sandbox ? 'Test digital download · $' : 'Buy digital download · $') + (prices[item.id] / 100).toFixed(2);
      form.append(button);
    });
  }
  const exactListing = item.listing_url || '';
  shopLink.href = exactListing || gallerySettings.shop_url || '#';
  shopLink.textContent = exactListing ? 'View this piece in store ↗' : 'Visit the shop ↗';
  shopLink.hidden = !(exactListing || gallerySettings.shop_url);
  document.getElementById('dialogInquiryLink').href = `/inquire?artwork=${encodeURIComponent(item.id)}`;
  if (!dialog.open) dialog.showModal();
}

function stepArtwork(direction) {
  if (dialogItems.length < 2) return;
  const index = (dialogIndex + direction + dialogItems.length) % dialogItems.length;
  showArtwork(dialogItems[index].id, dialogItems);
}

function openSurpriseArtwork() {
  const choices = visibleArtwork();
  if (!choices.length) return;
  const currentId = Number(featuredArtwork.dataset.artworkId || 0);
  const alternatives = choices.length > 1 ? choices.filter((item) => item.id !== currentId) : choices;
  const item = alternatives[Math.floor(Math.random() * alternatives.length)];
  showArtwork(item.id);
}

grid.addEventListener('click', (event) => {
  const saveButton = event.target.closest('[data-save-artwork-id]');
  if (saveButton) {
    event.preventDefault();
    event.stopPropagation();
    toggleSavedArtwork(saveButton.dataset.saveArtworkId);
    return;
  }
  const card = event.target.closest('[data-artwork-id]');
  if (card) showArtwork(card.dataset.artworkId);
});
grid.addEventListener('keydown', (event) => {
  const saveButton = event.target.closest('[data-save-artwork-id]');
  if (saveButton && (event.key === 'Enter' || event.key === ' ')) {
    event.preventDefault();
    event.stopPropagation();
    toggleSavedArtwork(saveButton.dataset.saveArtworkId);
  }
});
featuredArtwork.addEventListener('click', () => showArtwork(featuredArtwork.dataset.artworkId));
document.getElementById('closeDialog').addEventListener('click', () => dialog.close());
document.getElementById('previousArtwork').addEventListener('click', () => stepArtwork(-1));
document.getElementById('nextArtwork').addEventListener('click', () => stepArtwork(1));
document.getElementById('surpriseMe').addEventListener('click', openSurpriseArtwork);
document.getElementById('surpriseFilter').addEventListener('click', openSurpriseArtwork);
dialog.addEventListener('click', (event) => { if (event.target === dialog) dialog.close(); });
document.addEventListener('keydown', (event) => {
  if (!dialog.open) return;
  if (event.key === 'ArrowLeft') stepArtwork(-1);
  if (event.key === 'ArrowRight') stepArtwork(1);
});

document.querySelectorAll('[data-filter]').forEach((button) => {
  button.addEventListener('click', () => {
    selected = button.dataset.filter;
    shownArtworkCount = PAGE_SIZE;
    document.querySelectorAll('[data-filter]').forEach((item) => item.classList.toggle('active', item === button));
    const url = new URL(window.location.href);
    if (collectionExhibitions[selected]) url.searchParams.set('collection', selected);
    else url.searchParams.delete('collection');
    window.history.replaceState({}, '', `${url.pathname}${url.search}${url.hash}`);
    applyExhibition();
    setFeatured(dailySpotlight(visibleArtwork()));
    render();
  });
});

document.getElementById('loadMoreArt').addEventListener('click', () => {
  shownArtworkCount += PAGE_SIZE;
  render();
});

fetch('/api/gallery-artworks').then((response) => response.ok ? response.json() : []).then((items) => {
  artwork = items;
  saveFavoriteIds();
  applyExhibition();
  document.querySelectorAll('[data-filter]').forEach((button) => button.classList.toggle('active', button.dataset.filter === selected));
  setFeatured(dailySpotlight(visibleArtwork()));
  document.getElementById('totalWorks').textContent = `${artwork.length} ${artwork.length === 1 ? 'work' : 'works'} from the studio archive`;
  render();
  const requested = new URLSearchParams(location.search).get('artwork');
  if (!galleryEditorRequested && requested && /^[1-9][0-9]*$/.test(requested)) {
    showArtwork(requested, artwork);
    dialog.addEventListener('close', () => {
      const url = new URL(location.href);
      url.searchParams.delete('artwork');
      history.replaceState(history.state, '', url);
    }, {once:true});
  }
}).catch(() => { count.textContent = 'Artwork will appear here'; emptyState.hidden = false; });

// A public gallery can discourage easy downloading, but screenshots can never be fully prevented by a website.
document.addEventListener('contextmenu', (event) => {
  if (event.target.closest('.art-image, .dialog-image, .feature-frame')) event.preventDefault();
});
document.addEventListener('dragstart', (event) => {
  if (event.target.closest('.art-image img, .dialog-image img, .feature-frame img')) event.preventDefault();
});

const year = new Date().getFullYear();
document.getElementById('year').textContent = year;
document.getElementById('footerYear').textContent = year;

const galleryEditor = document.getElementById('galleryEditor');
function setExternalLink(element, url) {
  element.href = url || '#collection';
  element.hidden = !url;
  if (url) { element.target = '_blank'; element.rel = 'noreferrer'; }
}
function applyGallerySettings(settings) {
  gallerySettings = settings;
  const publicMode = settings.public_mode !== false;
  document.getElementById('privateStudioLink').hidden = publicMode;
  document.getElementById('manageGalleryLink').hidden = publicMode;
  document.getElementById('dialogStudioLink').hidden = publicMode;
  document.getElementById('emptyStudioLink').hidden = publicMode;
  document.getElementById('openGalleryEditor').hidden = publicMode || !galleryEditorRequested;
  const artistName = settings.artist_name || 'Jeffrey McKay';
  document.getElementById('artistName').textContent = artistName;
  document.getElementById('footerArtist').textContent = artistName;
  document.getElementById('galleryIntro').textContent = settings.intro || 'A living archive of color, story, texture, and Black imagination.';
  setExternalLink(document.getElementById('shopNav'), settings.shop_url);
  setExternalLink(document.getElementById('shopLink'), settings.shop_url);
  setExternalLink(document.getElementById('etsyLink'), settings.etsy_url);
  setExternalLink(document.getElementById('pinterestLink'), settings.pinterest_url);
  setExternalLink(document.getElementById('instagramLink'), settings.instagram_url);
  const contactLink = document.getElementById('contactLink');
  contactLink.href = settings.contact_email ? `mailto:${settings.contact_email}` : '#collection';
  contactLink.hidden = !settings.contact_email;
  document.getElementById('galleryLinkNote').hidden = Boolean(settings.shop_url || settings.etsy_url || settings.pinterest_url || settings.instagram_url || settings.contact_email);
}
fetch('/api/gallery-settings').then((response) => response.ok ? response.json() : null).then((settings) => { if (settings) applyGallerySettings(settings); });

if (galleryEditorRequested) {
  const openButton = document.getElementById('openGalleryEditor');
  openButton.addEventListener('click', () => {
    document.getElementById('settingArtistName').value = gallerySettings.artist_name || '';
    document.getElementById('settingIntro').value = gallerySettings.intro || '';
    document.getElementById('settingShopUrl').value = gallerySettings.shop_url || '';
    document.getElementById('settingEtsyUrl').value = gallerySettings.etsy_url || '';
    document.getElementById('settingPinterestUrl').value = gallerySettings.pinterest_url || '';
    document.getElementById('settingInstagramUrl').value = gallerySettings.instagram_url || '';
    document.getElementById('settingContactEmail').value = gallerySettings.contact_email || '';
    galleryEditor.showModal();
  });
  document.getElementById('saveGallerySettings').addEventListener('click', async (event) => {
    event.preventDefault();
    const settings = {
      artist_name: document.getElementById('settingArtistName').value,
      intro: document.getElementById('settingIntro').value,
      shop_url: document.getElementById('settingShopUrl').value,
      etsy_url: document.getElementById('settingEtsyUrl').value,
      pinterest_url: document.getElementById('settingPinterestUrl').value,
      instagram_url: document.getElementById('settingInstagramUrl').value,
      contact_email: document.getElementById('settingContactEmail').value,
    };
    const response = await fetch('/api/gallery-settings', {method:'PUT', headers:{'Content-Type':'application/json'}, body:JSON.stringify(settings)});
    if (!response.ok) return alert('Please check the links and contact email, then try again.');
    applyGallerySettings(await response.json());
    galleryEditor.close();
  });
}
