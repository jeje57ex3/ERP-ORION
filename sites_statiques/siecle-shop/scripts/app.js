(() => {
    'use strict';
    const products = window.SIEcleData.products;
    // LA CAISSE EST-ELLE OUVERTE ? Une seule fonction le dit, et tous les
    // textes commerciaux du site s'y referent. Les repartir en copies
    // separees les aurait fait diverger : il suffit d'en oublier une pour
    // qu'un client lise « aucun paiement reel » juste avant de payer
    // vraiment, ce qui est le mensonge le plus cher d'une boutique.
    const caisseOuverte = () => !!(window.SIEcleData
        && window.SIEcleData.boutique
        && window.SIEcleData.boutique.paiement);
    const $ = id => document.getElementById(id);
    const routes = ['home', 'collections', 'ensembles', 'ensemble-azur', 'lookbook', 'product', 'cart', 'siecle-id', 'journal', 'drop-room', 'archive', 'your-style', 'community', 'events', 'event-calendar', 'grand-show', 'event-golden-card', 'event-golden-map', 'event-tickets', 'event-live', 'event-support', 'community-design', 'design-studio', 'creator-space', 'the-creators', 'creator-awards', 'siecle-admin', 'livraison', 'retours', 'faq', 'contact'];
    const dynamicRoutes = ['journal', 'drop-room', 'archive', 'your-style', 'community', 'events', 'event-calendar', 'grand-show', 'event-golden-card', 'event-golden-map', 'event-tickets', 'event-live', 'event-support', 'community-design', 'design-studio', 'creator-space', 'the-creators', 'creator-awards', 'siecle-admin', 'livraison', 'retours', 'faq', 'contact'];
    const eventRoutes = ['events', 'event-calendar', 'grand-show', 'community-design', 'design-studio', 'the-creators', 'creator-awards', 'event-golden-card', 'event-golden-map', 'event-tickets', 'event-live', 'event-support'];
    const catOf = p => { if (/tailoring/i.test(p.category) || /pants|costume/i.test(p.name))
        return 'Tailoring'; if (/Ensemble Azur/i.test(p.name))
        return 'Ensembles'; if (/accessor|bandana/i.test(p.name))
        return 'Accessoires'; return 'Streetwear'; };
    products.forEach(p => { p.group = catOf(p); p.stock = Number.isFinite(Number(p.stock)) ? Math.max(0, Math.floor(Number(p.stock))) : 100; });
    products.push({ id: 'bandana-paisley-siecle', name: 'Bandana paisley SIÈCLE', sizes: ['Taille unique'], category: 'Accessoires', group: 'Accessoires', price: 10, image: 'assets/azur-bandana.svg', badge: 'Accessoire', stock: 100 });
    const sizes = ['S', 'M', 'L', 'XL', '2XL'];
    try {
        const legacyUser = JSON.parse(localStorage.getItem('scl-demo-user') || 'null');
        if (legacyUser && legacyUser.password) {
            localStorage.setItem('scl-demo-user', JSON.stringify({ name: legacyUser.name, email: legacyUser.email }));
        }
    }
    catch { }
    let cart = read('scl-cart', []), account = read('scl-account', null), favorites = read('scl-favorites', []), filter = 'Tout le vestiaire', selectedProduct = 0, selectedSize = 'M', detailView = 0, setSize = 'M', quizResult = ''; 
    let checkoutStep = 0;
    const INITIAL_STOCK_PER_PRODUCT = 100;
    function cleanStockName(value) { return String(value || '').replace(/[.…]+$/, '').trim(); }
    function stockKeyFor(name, suppliedId) {
        if (suppliedId) return String(suppliedId);
        const clean = cleanStockName(name);
        const product = products.find(p => cleanStockName(p.name) === clean);
        return product ? String(product.id || `catalogue:${cleanStockName(product.name)}`) : `special:${clean}`;
    }
    function stockForName(name, suppliedId) {
        const key = stockKeyFor(name, suppliedId);
        const product = products.find(p => String(p.id || `catalogue:${cleanStockName(p.name)}`) === key);
        return product ? Math.max(0, Math.floor(Number(product.stock ?? INITIAL_STOCK_PER_PRODUCT))) : INITIAL_STOCK_PER_PRODUCT;
    }
    function cartQtyFor(name, suppliedId) {
        const key = stockKeyFor(name, suppliedId);
        return cart.reduce((total, item) => {
            const itemKey = item.stockId || stockKeyFor(item.name);
            return total + (itemKey === key ? Math.max(0, Number(item.qty) || 0) : 0);
        }, 0);
    }
    // Clamp legacy local carts to the same 100-unit limit per reference, across all sizes.
    if (!Array.isArray(cart)) cart = [];
    const normalizedCart = [];
    cart.forEach(item => {
        const name = String(item.name || 'Article SIÈCLE');
        const stockId = item.stockId || stockKeyFor(name);
        const already = normalizedCart.reduce((total, line) => total + ((line.stockId || stockKeyFor(line.name)) === stockId ? line.qty : 0), 0);
        const qty = Math.min(Math.max(0, Math.floor(Number(item.qty) || 0)), Math.max(0, stockForName(name, stockId) - already));
        if (qty > 0) normalizedCart.push({ ...item, name, stockId, qty });
    });
    cart = normalizedCart;
    // --- Stockage local, formatage et utilitaires ---
    function read(k, f) { try {
        const raw = localStorage.getItem(k);
        if (raw === null) return f;
        try { return JSON.parse(raw); }
        catch { return raw; }
    }
    catch {
        return f;
    } }
    function safeSet(k, v) { try {
        localStorage.setItem(k, typeof v === 'string' ? v : JSON.stringify(v));
    }
    catch { } }
    function safeRemove(k) { try {
        localStorage.removeItem(k);
    }
    catch { } }
    function persist() { safeSet('scl-cart', cart); }
    function esc(s) { return String(s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c])); }
    function euro(n) { return Number(n).toLocaleString('fr-FR', { minimumFractionDigits: Number(n) % 1 ? 2 : 0, maximumFractionDigits: 2 }) + ' €'; }
    function displayPrice(p) { return p.priceLabel || euro(p.price); }
    function showToast(s) { const t = $('toast'); t.textContent = s; t.classList.add('show'); setTimeout(() => t.classList.remove('show'), 2300); }
    // --- Navigation et rendu des pages ---
    function go(route, replace = false) { let path = route || 'home'; if (!routes.includes(path) && !path.startsWith('product-'))
        path = 'home'; if (path.startsWith('product-')) {
        const n = Number(path.slice(8));
        selectedProduct = Number.isFinite(n) ? Math.max(0, Math.min(products.length - 1, n)) : 0;
        path = 'product';
    } if (location.hash.slice(1) !== route) {
        (replace ? history.replaceState : history.pushState).call(history, null, '', '#' + route);
    } document.querySelectorAll('.page').forEach(x => x.classList.toggle('active', x.id === path || x.id === 'dynamic' && dynamicRoutes.includes(path))); document.querySelectorAll('[data-page]').forEach(x => x.classList.toggle('active', x.dataset.page === path || (x.dataset.page === 'ensembles' && ['ensemble-azur', 'lookbook'].includes(path)) || (x.dataset.page === 'events' && eventRoutes.includes(path)))); const eventSubnav = $('eventSubnav'); if (eventSubnav) { eventSubnav.hidden = !eventRoutes.includes(path); eventSubnav.querySelectorAll('[data-event-page]').forEach(link => { const target = link.dataset.eventPage; const active = target === path || (target === 'events' && ['community-design','design-studio','the-creators','creator-awards','event-golden-card','event-golden-map','event-live','event-support'].includes(path)) || (target === 'community-design' && path === 'design-studio'); link.classList.toggle('active', active); if (active) link.setAttribute('aria-current', 'page'); else link.removeAttribute('aria-current'); }); } window.scrollTo({ top: 0, behavior: 'instant' }); if (path === 'collections')
        renderCatalog(); if (path === 'product')
        renderDetail(); if (path === 'cart')
        renderCart(); if (path === 'siecle-id')
        renderAccount(); if (path === 'lookbook')
        renderLook(); if (dynamicRoutes.includes(path))
        renderDynamic(path); applyLanguage(currentLanguage); }
    document.addEventListener('click', e => { const a = e.target.closest('a[href^="#"]'); if (!a)
        return; const hash = a.getAttribute('href').slice(1); if (a.dataset.filterLink) {
        filter = a.dataset.filterLink;
        setTimeout(renderCatalog, 0);
    } if (hash === 'collections' && a.closest('.actions'))
        setTimeout(() => { $('productSearch')?.focus(); }, 20); if (routes.includes(hash) || hash.startsWith('product-')) {
        e.preventDefault();
        go(hash);
    } });
    window.addEventListener('hashchange', () => go(location.hash.slice(1), true));
    // --- Catalogue, favoris et panier ---
    function add(name, size, price, suppliedStockId) {
        const stockId = stockKeyFor(name, suppliedStockId);
        const stock = stockForName(name, stockId);
        if (cartQtyFor(name, stockId) >= stock) {
            showToast(`Limite atteinte : ${stock} unités maximum pour cet article.`);
            return false;
        }
        const line = cart.find(x => (x.stockId || stockKeyFor(x.name)) === stockId && x.size === size);
        if (line) line.qty++;
        else cart.push({ name, size, price, qty: 1, stockId });
        persist(); renderCount();
        if ($('cart').classList.contains('active')) renderCart();
        showToast(`${name} · ${size} ajouté au panier`);
        return true;
    }
    function renderCount() { $('cartCount').textContent = cart.reduce((n, x) => n + (Number(x.qty) || 0), 0); }
    function productCard(p, index) {
        const image = p.image || 'assets/product.svg';
        const hasPhoto = image !== 'assets/product.svg';
        const status = p.suspended ? 'Indisponible · TAG SUSPENDU' : (p.badge || p.group);
        const visual = hasPhoto
            ? `<img src="${esc(image)}" alt="${esc(p.name)}" loading="lazy" decoding="async">`
            : `<div class="no-photo" aria-label="Photo produit en attente"><span class="no-photo-monogram">SCL</span><span class="no-photo-label">VISUEL À VENIR</span></div>`;
        return `<article class="product-card"><a href="#product-${index}" aria-label="Voir ${esc(p.name)}${p.suspended ? ' — indisponible' : ''}"><div class="product-visual ${hasPhoto ? 'has-photo' : 'is-placeholder'}"><span class="product-chip">${esc(status)}</span>${visual}<span class="quick-add">${p.suspended ? 'Indisponible' : 'Découvrir la pièce ↗'}</span></div></a><button class="favorite-toggle ${favorites.includes(p.name) ? 'saved' : ''}" data-favorite="${esc(p.name)}" aria-label="${favorites.includes(p.name) ? 'Retirer des' : 'Ajouter aux'} favoris">${favorites.includes(p.name) ? '♥' : '♡'}</button><div class="product-meta"><span>${esc(p.name)}</span><span>${displayPrice(p)}</span></div><div class="product-sub">${esc(p.category)} · ${p.sizes.join(' · ')} · ${p.colorCount === null ? 'couleurs non lisibles' : p.colorCount + ' couleur(s)'} · ${esc(p.technique || 'technique non indiquée')} · ${p.suspended ? 'indisponible' : 'disponible'}${hasPhoto ? '' : ' · photo à importer'}</div>${p.suspended ? '' : `<div class="product-stock-mini"><span class="stock-indicator" aria-hidden="true"></span>${Number(p.stock ?? INITIAL_STOCK_PER_PRODUCT)} unités disponibles</div>`}</article>`;
    }
    document.addEventListener('click', e => { const b = e.target.closest('[data-favorite]'); if (!b)
        return; e.preventDefault(); e.stopPropagation(); const n = b.dataset.favorite; favorites = favorites.includes(n) ? favorites.filter(x => x !== n) : [...favorites, n]; safeSet('scl-favorites', favorites); b.classList.toggle('saved', favorites.includes(n)); b.textContent = favorites.includes(n) ? '♥' : '♡'; b.setAttribute('aria-label', favorites.includes(n) ? 'Retirer des favoris' : 'Ajouter aux favoris'); });
    function renderCatalog() { const host = $('catalogGrid'); if (!host)
        return; const q = $('productSearch').value.trim().toLocaleLowerCase('fr'); const pending = products.filter(p => !p.image || p.image === 'assets/product.svg').length; const shown = products.map((p, i) => ({ ...p, i })).filter(p => p.image && p.image !== 'assets/product.svg' && (filter === 'Tout le vestiaire' || p.group === filter) && (!q || (p.name + ' ' + p.category + ' ' + p.group).toLocaleLowerCase('fr').includes(q))); host.innerHTML = shown.map(p => productCard(p, p.i)).join('') || '<p class="catalog-message">Aucune pièce avec visuel ne correspond à cette recherche.</p>'; if (pending) host.insertAdjacentHTML('beforeend', `<p class="catalog-photo-note">${pending} autres références restent dans le catalogue et seront réaffichées dès que leurs photos originales seront récupérées.</p>`); $('productCount').textContent = `${shown.length} pièce${shown.length > 1 ? 's' : ''}`; }
    const filterNames = ['Tout le vestiaire', 'Streetwear', 'Ensembles', 'Tailoring', 'Accessoires'];
    $('filters').innerHTML = filterNames.map(x => `<button class="filter ${x === filter ? 'active' : ''}" data-filter="${x}">${x}</button>`).join('');
    $('filters').addEventListener('click', e => { const b = e.target.closest('[data-filter]'); if (!b)
        return; filter = b.dataset.filter; $('filters').querySelectorAll('.filter').forEach(x => x.classList.toggle('active', x === b)); renderCatalog(); });
    $('productSearch').addEventListener('input', renderCatalog);
    function renderHome() { const host = $('homeProducts'); const featured = products.filter(p => !p.suspended && p.image && p.image !== 'assets/product.svg' && (p.group === 'Streetwear' || p.name.includes('Azur'))).slice(0, 4); host.innerHTML = featured.map(p => productCard(p, products.indexOf(p))).join('') || '<p class="catalog-message">La sélection arrive bientôt.</p>'; }
    function productTabContent(p, key, imageCount) {
        const name = p.name.replace(/[.…]+$/, '').trim();
        const sizesText = (p.sizes || []).join(', ') || 'Non renseignées';
        const techniqueText = p.technique ? `Technique indiquée au catalogue : ${p.technique}.` : 'Aucune technique de personnalisation n’est renseignée dans le catalogue.';
        const colorText = p.colorCount === null || p.colorCount === undefined ? 'Nombre de coloris non communiqué.' : `${p.colorCount} coloris indiqué${p.colorCount > 1 ? 's' : ''} au catalogue.`;
        const tabData = {
            description: ['Description', p.note || `${name} rejoint le vestiaire SIÈCLE. Retrouvez ses vues, les tailles actuellement référencées et les informations disponibles sur cette fiche. ${techniqueText} ${colorText}`],
            materials: ['Matières & Fabrication', 'La composition exacte, le grammage, les finitions et le lieu de fabrication ne sont pas documentés dans les données actuellement disponibles. Ces informations seront précisées après confirmation auprès du fournisseur.'],
            dimensions: ['Dimensions & Coupe', `Tailles référencées : ${sizesText}. Les mesures précises du vêtement, la gradation et les indications de coupe détaillées restent à confirmer. Un guide de mesures certifié sera ajouté dès réception des informations fournisseur.`],
            care: ['Entretien', 'Les consignes exactes dépendent de la composition et des finitions du vêtement. En attendant une fiche d’entretien confirmée, référez-vous à l’étiquette présente sur le produit et évitez de suivre des indications non vérifiées.'],
            delivery: ['Livraison & Retours', (caisseOuverte() ? 'Vos commandes sont préparées puis expédiées depuis notre atelier. Les frais de livraison s’affichent au moment du paiement.' : 'Les délais, frais, zones de livraison et modalités de retour restent à confirmer. Cette boutique est actuellement une démonstration : aucun paiement réel ni traitement de commande n’est connecté.')],
            reviews: ['Avis clients', 'Aucun avis client vérifié n’est encore publié pour cette pièce. Les retours seront affichés ici lorsqu’ils pourront être rattachés à des commandes réelles.']
        };
        const item = tabData[key] || tabData.description;
        return `<h4>${esc(item[0])}</h4><p>${esc(item[1])}</p>`;
    }
    function setProductTab(p, key, imageCount) {
        const panel = $('productTabPanel');
        if (!panel) return;
        panel.innerHTML = productTabContent(p, key, imageCount);
        document.querySelectorAll('[data-product-tab]').forEach(b => {
            const active = b.dataset.productTab === key;
            b.classList.toggle('active', active);
            b.setAttribute('aria-selected', String(active));
        });
    }
    function renderDetail() {
        const p = products[selectedProduct];
        if (!p) return;
        const productName = p.name.replace(/[.…]+$/, '').trim();
        selectedSize = (p.sizes || []).includes('M') ? 'M' : ((p.sizes || [])[0] || 'Taille unique');
        detailView = 0;
        const detailImages = (p.gallery && p.gallery.length ? p.gallery : (p.image && p.image !== 'assets/product.svg' ? [p.image] : [])).filter(Boolean);
        const hasImages = detailImages.length > 0;
        const mainImage = hasImages ? detailImages[0] : '';
        const status = p.suspended ? 'Indisponible · TAG SUSPENDU' : (p.badge || 'Disponible');
        const productStock = stockForName(productName, p.id);
        const colorText = p.colorCount === null || p.colorCount === undefined ? 'Non communiqué' : `${p.colorCount} coloris`;
        const techniqueText = p.technique || 'Non renseignée';
        const imageMarkup = hasImages
            ? `<img id="productModel" class="product-editorial-image" src="${esc(mainImage)}" alt="${esc(productName)} — vue 1" decoding="async">`
            : `<div class="no-photo no-photo-detail"><span class="no-photo-monogram">SCL</span><span class="no-photo-label">VISUEL À VENIR</span></div>`;
        const thumbnails = detailImages.length > 1
            ? `<div class="product-editorial-thumbs" role="group" aria-label="Choisir une vue">${detailImages.map((src, i) => `<button class="product-editorial-thumb ${i === 0 ? 'selected' : ''}" type="button" data-product-view="${i}" aria-label="Afficher la vue ${i + 1}"><img src="${esc(src)}" alt="" loading="lazy" decoding="async"></button>`).join('')}</div>`
            : '';
        const tabs = [
            ['description', 'Description'], ['materials', 'Matières & Fabrication'],
            ['dimensions', 'Dimensions & Coupe'], ['care', 'Entretien'],
            ['delivery', 'Livraison & Retours'], ['reviews', 'Avis clients']
        ];
        const tabMarkup = tabs.map(([key, label], i) => `<button class="signature-tab ${i === 0 ? 'active' : ''}" type="button" role="tab" aria-selected="${i === 0 ? 'true' : 'false'}" data-product-tab="${key}">${label}</button>`).join('');
        const availableRelated = products.map((x, i) => ({ ...x, _index: i }))
            .filter(x => x._index !== selectedProduct && !x.suspended && x.image && x.image !== 'assets/product.svg' && x.group === p.group)
            .slice(0, 3);
        const relatedMarkup = availableRelated.length
            ? `<section class="section product-related"><div class="section-head"><div><span class="eyebrow">À découvrir également</span><h2>Dans le même univers.</h2></div><a class="button text" href="#collections">Voir le vestiaire ↗</a></div><div class="product-grid">${availableRelated.map(x => productCard(x, x._index)).join('')}</div></section>`
            : '';
        $('productDetail').innerHTML = `
          <div class="product-editorial">
            <div class="product-editorial-atmosphere" aria-hidden="true"></div>
            <div class="product-editorial-copy">
              <span class="signature-kicker">SIÈCLE · OBJET Nº ${String(selectedProduct + 1).padStart(3, '0')} · ${esc(p.category || p.group || 'VESTIAIRE')}</span>
              <h1>${esc(productName)}<span class="product-editorial-period">.</span></h1>
              <div class="product-editorial-price">${displayPrice(p)} <span>· ${p.suspended ? 'Référence suspendue' : 'Prix affiché à confirmer'}</span></div>
              <p class="product-editorial-status ${p.suspended ? 'is-suspended' : ''}">${esc(status)}</p>
              <div class="signature-rule"></div>
              <p>${esc(p.note || `Une pièce du vestiaire SIÈCLE, présentée dans une approche sobre et éditoriale. Parcourez les différentes vues, consultez les informations disponibles et choisissez la taille qui vous convient.`)}</p>
              <div class="product-editorial-facts"><span>${esc(p.category || p.group || 'Catégorie non renseignée')}</span><span>${esc(techniqueText)}</span><span>${esc(colorText)}</span></div>
              <a class="signature-outline product-detail-link" href="#product-details">Découvrir les détails <span>↓</span></a>
            </div>
            <div class="product-editorial-stage">
              <div class="product-editorial-stage-frame">${imageMarkup}</div>
              ${detailImages.length > 1 ? `<button class="product-gallery-arrow prev" type="button" data-gallery-step="-1" aria-label="Vue précédente">‹</button><button class="product-gallery-arrow next" type="button" data-gallery-step="1" aria-label="Vue suivante">›</button>` : ''}
              <div class="product-gallery-counter" id="productGalleryCounter">${hasImages ? `01 / ${String(detailImages.length).padStart(2, '0')}` : 'VISUEL À VENIR'}</div>
              ${thumbnails}
            </div>
            <aside class="product-editorial-buy">
              <span class="signature-overline">LA PIÈCE · MMXXVI</span>
              <h2>La pièce,<br><em>à votre mesure.</em></h2>
              <label class="size-label" for="detailSizes">Choisir une taille <span id="detailSize">${esc(selectedSize)}</span></label>
              <div class="sizes signature-sizes product-size-grid" id="detailSizes">${(p.sizes || ['Taille unique']).map(s => `<button class="size-btn ${s === selectedSize ? 'selected' : ''}" type="button" data-size="${esc(s)}">${esc(s)}</button>`).join('')}</div>
              <a class="signature-size-guide" href="#product-details" data-product-guide>Guide des tailles <span>↗</span></a>
              ${p.suspended ? '' : `<p class="product-stock-note"><span class="stock-indicator" aria-hidden="true"></span><strong>${productStock} unités disponibles</strong><small>Stock de démonstration · tailles cumulées, non synchronisé entre visiteurs</small></p>`}
              <button class="signature-add" id="detailAdd" type="button" ${p.suspended ? 'disabled aria-disabled="true"' : ''}>${p.suspended ? 'Indisponible' : 'Ajouter au panier'} <span>${displayPrice(p)}</span></button>
              <button class="signature-now" id="detailBuyNow" type="button" ${p.suspended ? 'disabled aria-disabled="true"' : ''}>Acheter maintenant</button>
              <div class="signature-services">
                <div><span class="service-mark">↗</span><span>Livraison <b>à confirmer</b></span></div>
                <div><span class="service-mark">↺</span><span>Retours <b>conditions à confirmer</b></span></div>
                <div><span class="service-mark">◇</span><span>Paiement <b>démo uniquement</b></span></div>
              </div>
              ${p.suspended ? '<p class="product-editorial-notice">Cette référence ne peut pas être ajoutée au panier tant que son statut fournisseur reste suspendu.</p>' : (caisseOuverte() ? '' : '<p class="product-editorial-notice">Site de démonstration · les informations commerciales restent à confirmer.</p>')}
            </aside>
            <div class="product-editorial-scroll"><span>01 — ${String(detailImages.length || 1).padStart(2, '0')}</span><a href="#product-details">DÉCOUVRIR LES DÉTAILS ↓</a><span>PARIS · MMXXVI</span></div>
          </div>
          <section class="signature-details product-detail-sections" id="product-details">
            <div class="signature-details-head"><span class="signature-kicker">LA PIÈCE, DE PLUS PRÈS</span><h2>Découvrir les détails</h2><p>Une pièce. Chaque détail a sa place.</p></div>
            <div class="signature-tabs product-detail-tabs" role="tablist" aria-label="Détails du produit">${tabMarkup}</div>
            <div class="signature-tab-panel" id="productTabPanel" role="tabpanel">${productTabContent(p, 'description', detailImages.length)}</div>
            <div class="signature-description">
              <div><span class="signature-kicker">L’INTENTION</span><h3>Description<br><em>complète.</em></h3><p>${esc(p.note || `${productName} s’inscrit dans le vestiaire SIÈCLE. Cette fiche rassemble les informations disponibles dans le catalogue et les vues du produit. Les caractéristiques techniques non confirmées seront précisées après validation fournisseur.`)}</p></div>
              <div class="signature-benefits product-facts-grid">
                <article><span class="product-fact-icon">01</span><div><b>Référence catalogue</b><span>${esc(p.id || 'Maison SIÈCLE')}</span></div></article>
                <article><span class="product-fact-icon">02</span><div><b>Tailles référencées</b><span>${esc((p.sizes || []).join(' · ') || 'Non renseignées')}</span></div></article>
                <article><span class="product-fact-icon">03</span><div><b>Technique indiquée</b><span>${esc(techniqueText)}</span></div></article>
                <article><span class="product-fact-icon">04</span><div><b>Galerie produit</b><span>${detailImages.length} vue${detailImages.length > 1 ? 's' : ''} disponible${detailImages.length > 1 ? 's' : ''}</span></div></article>
              </div>
            </div>
          </section>
          ${relatedMarkup}`;
        const root = $('productDetail');
        const sizeHost = $('detailSizes');
        if (sizeHost) sizeHost.addEventListener('click', e => {
            const b = e.target.closest('[data-size]');
            if (!b) return;
            selectedSize = b.dataset.size;
            $('detailSize').textContent = selectedSize;
            sizeHost.querySelectorAll('[data-size]').forEach(x => x.classList.toggle('selected', x === b));
        });
        const showProductView = index => {
            if (!detailImages.length || !$('productModel')) return;
            detailView = (index + detailImages.length) % detailImages.length;
            const image = $('productModel');
            image.style.opacity = '.25';
            const nextSrc = detailImages[detailView];
            window.setTimeout(() => { image.src = nextSrc; image.alt = `${productName} — vue ${detailView + 1}`; image.style.opacity = '1'; }, 100);
            $('productGalleryCounter').textContent = `${String(detailView + 1).padStart(2, '0')} / ${String(detailImages.length).padStart(2, '0')}`;
            root.querySelectorAll('[data-product-view]').forEach(b => b.classList.toggle('selected', Number(b.dataset.productView) === detailView));
        };
        root.querySelectorAll('[data-product-view]').forEach(b => b.addEventListener('click', () => showProductView(Number(b.dataset.productView))));
        root.querySelectorAll('[data-gallery-step]').forEach(b => b.addEventListener('click', () => showProductView(detailView + Number(b.dataset.galleryStep))));
        root.querySelectorAll('[data-product-tab]').forEach(b => b.addEventListener('click', () => setProductTab(p, b.dataset.productTab, detailImages.length)));
        root.querySelector('[data-product-guide]')?.addEventListener('click', () => setProductTab(p, 'dimensions', detailImages.length));
        $('detailAdd')?.addEventListener('click', () => { if (!p.suspended) add(productName, selectedSize, p.price, p.id); });
        $('detailBuyNow')?.addEventListener('click', () => { if (p.suspended) return; if (add(productName, selectedSize, p.price, p.id)) go('cart'); });
    }
    function renderLook() { const outfit = [{ name: 'Chemise rayée Azur', price: 65, stockId: 'look001-chemise', img: 'assets/azur-shirt.svg' }, { name: 'Jean ample noir', price: 65, stockId: 'look001-jean', img: 'assets/azur-jeans.svg' }, { name: 'Bandana paisley', price: 10, stockId: 'bandana-paisley-siecle', img: 'assets/azur-bandana.svg' }]; $('lookItems').innerHTML = outfit.map((x, i) => `<div class="outfit-item"><div><strong>${x.name}</strong><small>${euro(x.price)} · prix indicatif</small><small class="outfit-stock">100 unités disponibles</small></div><select aria-label="Taille pour ${x.name}" data-look-size="${i}">${sizes.map(s => `<option>${s}</option>`).join('')}</select></div>`).join(''); $('addLook').onclick = () => { const results = outfit.map((x, i) => add(x.name, $(`[data-look-size="${i}"]`).value, x.price, x.stockId)); if (results.every(Boolean)) showToast('LOOK 001 ajouté · 140 €'); else showToast('Une ou plusieurs pièces ont atteint leur limite de 100 unités.'); }; }
    $('setSizes').innerHTML = ['XS', 'S', 'M', 'L', 'XL'].map(s => `<button class="size-btn ${s === setSize ? 'selected' : ''}" data-set-size="${s}">${s}</button>`).join('');
    $('setSizes').addEventListener('click', e => { const b = e.target.closest('[data-set-size]'); if (!b)
        return; setSize = b.dataset.setSize; $('setSizes').querySelectorAll('button').forEach(x => x.classList.toggle('selected', x === b)); });
    $('addSet').addEventListener('click', () => add('Ensemble SIÈCLE — Signature', setSize, 140, 'ensemble-siecle-signature'));
    $('buyNow').addEventListener('click', () => { if (add('Ensemble SIÈCLE — Signature', setSize, 140, 'ensemble-siecle-signature')) go('cart'); });
    const signatureViews = { face: { src: 'assets/images/ensemble-signature-face.webp', alt: 'Deux modèles en ensemble SIÈCLE noir, vue de face', label: '01 / 02 · FACE' }, dos: { src: 'assets/images/ensemble-signature-dos.webp', alt: 'Deux modèles en ensemble SIÈCLE noir, vue de dos', label: '02 / 02 · DOS' } };
    function setSignatureView(which) { const v = signatureViews[which] || signatureViews.face; const image = $('setModel'); image.style.opacity = '.25'; setTimeout(() => { image.src = v.src; image.alt = v.alt; image.style.opacity = '1'; }, 110); $('setViewLabel').textContent = v.label; document.querySelectorAll('.signature-thumb').forEach(b => b.classList.toggle('selected', b.dataset.view === which)); }
    document.querySelectorAll('.signature-thumb').forEach(b => b.addEventListener('click', () => setSignatureView(b.dataset.view)));
    document.querySelector('.signature-arrow.prev').addEventListener('click', () => setSignatureView($('setModel').src.includes('face') ? 'dos' : 'face'));
    document.querySelector('.signature-arrow.next').addEventListener('click', () => setSignatureView($('setModel').src.includes('face') ? 'dos' : 'face'));
    const signatureCopy = { description: ['Description', 'L’ensemble associe un hoodie à capuche brodé et un pantalon coordonné dans une silhouette noire, ample et affirmée.'], materials: ['Matières & Fabrication', 'Coton lourd 420 g/m². Les informations détaillées sur la composition et le lieu de fabrication sont à confirmer par la maison.'], dimensions: ['Dimensions & Coupe', 'Coupe structurée et ample. Tailles proposées : XS, S, M, L et XL. Un guide de mesures détaillé sera ajouté dès validation des gradations.'], care: ['Entretien', 'Retourner les pièces avant lavage. Laver avec des couleurs similaires et suivre les indications figurant sur l’étiquette intérieure.'], delivery: ['Livraison & Retours', 'Livraison annoncée sous 2–4 jours. Retours sous 14 jours. Modalités finales à confirmer avant toute commande réelle.'], reviews: ['Avis clients', 'Aucun avis client vérifié n’est encore publié pour cette pièce.'] };
    function showSignatureTab(key) { const item = signatureCopy[key] || signatureCopy.description; $('signaturePanel').innerHTML = '<h4>' + item[0] + '</h4><p>' + item[1] + '</p>'; document.querySelectorAll('.signature-tab').forEach(b => { const active = b.dataset.signatureTab === key; b.classList.toggle('active', active); b.setAttribute('aria-selected', String(active)); }); }
    document.querySelectorAll('.signature-tab').forEach(b => b.addEventListener('click', () => showSignatureTab(b.dataset.signatureTab)));
    document.querySelector('.signature-size-guide').addEventListener('click', () => showSignatureTab('dimensions'));
    showSignatureTab('description');
    const signatureDialog = $('signatureVideo');
    document.querySelector('.video-open').addEventListener('click', () => signatureDialog.showModal());
    document.querySelector('.video-close').addEventListener('click', () => signatureDialog.close());
    function renderCart() {
        const total = cart.reduce((a, x) => a + x.price * x.qty, 0);
        $('cartItems').innerHTML = cart.length ? cart.map((x, i) => {
            const stock = stockForName(x.name, x.stockId);
            const totalForReference = cartQtyFor(x.name, x.stockId);
            const canIncrease = totalForReference < stock;
            return `<div class="cart-line"><div>${esc(x.name)}<small>TAILLE ${esc(x.size)} · ${euro(x.price)} / PIÈCE</small><small class="cart-stock-note">Limite : ${stock} unités par référence, toutes tailles confondues</small></div><div class="quantity"><button data-qty="${i}" data-delta="-1" aria-label="Diminuer">−</button><span>${x.qty}</span><button data-qty="${i}" data-delta="1" aria-label="Augmenter" ${canIncrease ? '' : 'disabled'}>+</button></div><button class="remove" data-remove="${i}">RETIRER</button></div>`;
        }).join('') : '<p class="empty-cart">VOTRE PANIER EST ENCORE VIDE.</p>';
        $('cartTotal').textContent = euro(total);
        renderCount();
        $('cartItems').querySelectorAll('[data-qty]').forEach(b => b.onclick = () => {
            const i = Number(b.dataset.qty);
            if (!cart[i]) return;
            const delta = Number(b.dataset.delta);
            if (delta > 0 && cartQtyFor(cart[i].name, cart[i].stockId) >= stockForName(cart[i].name, cart[i].stockId)) {
                showToast(`Limite atteinte : ${stockForName(cart[i].name, cart[i].stockId)} unités maximum pour cet article.`);
                return;
            }
            cart[i].qty += delta;
            if (cart[i].qty < 1) cart.splice(i, 1);
            persist(); renderCart();
        });
        $('cartItems').querySelectorAll('[data-remove]').forEach(b => b.onclick = () => { cart.splice(Number(b.dataset.remove), 1); persist(); renderCart(); });
        renderCheckout();
    }
    function renderCheckout() { const host = $('checkoutPanel'); $('checkout').hidden = checkoutStep > 0; if (checkoutStep === 0) {
        host.innerHTML = '';
        $('checkout').disabled = !cart.length;
        $('checkout').onclick = () => { if (!cart.length)
            return; checkoutStep = 1; renderCheckout(); };
        return;
    } host.innerHTML = `<div class="checkout-panel"><div class="steps"><span class="step ${checkoutStep === 1 ? 'active' : ''}">01 · Identification</span><span class="step ${checkoutStep === 2 ? 'active' : ''}">02 · Livraison</span><span class="step ${checkoutStep === 3 ? 'active' : ''}">03 · Paiement</span></div><div id="checkoutStage"></div></div>`; const stage = $('checkoutStage'); $('checkout').onclick = () => { }; if (checkoutStep === 1) {
        stage.innerHTML = `<h2>Vos coordonnées</h2><label class="field">Adresse e-mail<input type="email" id="orderEmail" required placeholder="nom@exemple.fr"></label><button class="button" id="nextIdentity">Continuer ↗</button>`;
        stage.querySelector('#nextIdentity').onclick = () => { if (!$('orderEmail').reportValidity())
            return; safeSet('scl-demo-email', $('orderEmail').value); checkoutStep = 2; renderCheckout(); };
    }
    else if (checkoutStep === 2) {
        stage.innerHTML = `<h2>Mode de livraison</h2><label class="field"><select id="delivery"><option>Livraison à domicile</option><option>Point relais</option></select></label><div class="form-grid"><label class="field">Prénom<input required id="firstName"></label><label class="field">Nom<input required id="lastName"></label><label class="field wide">Adresse<input required id="address"></label><label class="field">Code postal<input required id="postal"></label><label class="field">Ville<input required id="city"></label></div><p class="detail-note">Tarifs et modalités de livraison à confirmer.</p><button class="button" id="nextDelivery">Continuer ↗</button>`;
        stage.querySelector('#nextDelivery').onclick = () => { const fields = [...stage.querySelectorAll('input')]; if (fields.some(x => !x.reportValidity()))
            return; safeSet('scl-demo-address', fields.map(x => x.value)); checkoutStep = 3; renderCheckout(); };
    }
    else {
        // ─── LE PAIEMENT RÉEL, OU LA DÉMONSTRATION ───────────────────────────
        //
        // `window.SIEcleData.boutique` n'est posé que par le catalogue rendu
        // par Orion ERP. Quand le site est servi depuis son propre dossier de
        // fichiers, cet objet est ABSENT et le parcours de démonstration
        // d'origine est conservé tel quel.
        //
        // C'est la seule dégradation acceptable : afficher un bouton
        // « Payer » sans boutique derrière encaisserait dans le vide, et le
        // client attendrait une commande que rien n'aurait enregistrée.
        const boutique = (window.SIEcleData && window.SIEcleData.boutique) || null;
        const totalPanier = cart.reduce((a, x) => a + x.price * x.qty, 0);
        if (!boutique || !boutique.paiement) {
            stage.innerHTML = `<h2>Paiement de démonstration</h2><p>Aucun paiement ne sera demandé ou effectué. Confirmez pour enregistrer une commande fictive dans ce navigateur.</p><p class="eyebrow">TOTAL INDICATIF · ${euro(totalPanier)}</p><button class="button dark" id="confirmDemo">Confirmer la commande démo ↗</button>`;
            stage.querySelector('#confirmDemo').onclick = () => { let orders = read('scl-orders', []); orders.push({ date: new Date().toLocaleDateString('fr-FR'), total: totalPanier, lines: cart.reduce((a, x) => a + x.qty, 0) }); safeSet('scl-orders', orders); cart = []; persist(); checkoutStep = 0; renderCart(); showToast('Commande démo enregistrée · Aucun paiement effectué'); };
            return;
        }
        stage.innerHTML = `<h2>Paiement sécurisé</h2><p>Vous allez être redirigé vers Stripe, notre prestataire de paiement, pour régler votre commande. Votre numéro de carte ne transite jamais par ce site.</p><p class="eyebrow">TOTAL · ${euro(totalPanier)}</p><p class="status" id="payNote" aria-live="polite"></p><button class="button dark" id="payNow">Payer ${euro(totalPanier)} ↗</button>`;
        stage.querySelector('#payNow').onclick = async () => {
            const bouton = stage.querySelector('#payNow');
            const note = stage.querySelector('#payNote');
            bouton.disabled = true;
            note.textContent = 'Préparation du paiement…';
            // LE SLUG EST RETROUVÉ DANS LE CATALOGUE, pas stocké dans le panier.
            // Les paniers déjà posés dans les navigateurs ne portent que le nom
            // et l'identifiant fournisseur : exiger un slug les aurait tous
            // rendus impayables du jour au lendemain.
            const adresse = read('scl-demo-address', []) || [];
            const lignes = cart.map(x => {
                const fiche = products.find(p => String(p.id) === String(x.stockId))
                           || products.find(p => p.name === x.name);
                return (fiche && fiche.slug) ? { slug: fiche.slug, quantity: x.qty, size: x.size } : null;
            });
            if (lignes.some(l => !l)) {
                note.textContent = "Un article de votre panier n'est plus au catalogue. Retirez-le pour continuer.";
                bouton.disabled = false;
                return;
            }
            try {
                const reponse = await fetch('/api/v1/siecle/create-checkout-session/', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({
                        site: boutique.slug,
                        items: lignes,
                        email: read('scl-demo-email', '') || '',
                        name: [adresse[0], adresse[1]].filter(Boolean).join(' '),
                        shipping_address: adresse.slice(2).filter(Boolean).join(', '),
                        success_url: location.origin + '/?commande=payee',
                        cancel_url: location.origin + '/?commande=annulee'
                    })
                });
                const data = await reponse.json().catch(() => ({}));
                if (!reponse.ok || !data.checkout_url) {
                    note.textContent = data.error || 'Le paiement est momentanément indisponible.';
                    bouton.disabled = false;
                    return;
                }
                // LE PANIER N'EST PAS VIDÉ ICI. Le client peut encore renoncer sur
                // la page de Stripe ; le vider maintenant lui ferait retrouver une
                // boutique vide après un simple retour en arrière. Il est vidé au
                // retour, et seulement si le paiement a abouti.
                location.href = data.checkout_url;
            }
            catch (e) {
                note.textContent = 'Connexion au paiement impossible. Réessayez dans un instant.';
                bouton.disabled = false;
            }
        };
    } }
    // --- Profil local SIÈCLE ID (démonstration uniquement) ---
    function renderAccount() { const host = $('accountContent'); if (account) {
        const orders = read('scl-orders', []);
        host.innerHTML = `<div class="account-grid"><section class="account-card"><h2>Bonjour, ${esc(account.name || '')}</h2><p class="detail-note">${esc(account.email || '')}</p><h3>Adresses</h3><p class="detail-note">${esc((read('scl-demo-address', []) || []).join(', ') || 'Aucune adresse enregistrée. À compléter à la livraison.')}</p><h3>Favoris & préférences</h3><p class="detail-note">${favorites.length ? favorites.map(esc).join(' · ') : 'Aucun favori pour le moment.'}</p><label class="field">Univers préféré<select id="accountPreference"><option>Streetwear</option><option>Tailoring</option><option>Ensembles</option><option>Accessoires</option></select></label><p class="detail-note">Préférence conservée dans ce navigateur.</p><a class="button" href="#creator-space">Ouvrir mon Creator Space ↗</a><button class="button" id="logout">Se déconnecter</button></section><section class="account-card"><h2>Mes commandes</h2>${orders.length ? orders.map(o => `<p class="detail-note">${esc(o.date)} · ${o.lines} article(s) · ${euro(o.total)} · démo</p>`).join('') : '<p class="detail-note">Aucune commande enregistrée.</p>'}<p class="detail-note">Données stockées localement dans ce navigateur, sans compte serveur.</p></section></div>`;
        const pref = read('scl-preference', 'Streetwear');
        $('accountPreference').value = pref;
        $('accountPreference').onchange = () => safeSet('scl-preference', $('accountPreference').value);
        $('logout').onclick = () => { account = null; safeRemove('scl-account'); renderAccount(); };
        return;
    } host.innerHTML = `<div class="account-grid"><form class="account-card" id="loginForm"><h2>Accès local</h2><label class="field">E-mail<input type="email" name="email" required></label><button class="button">Continuer ↗</button><p class="detail-note">Accès de démonstration : aucun mot de passe n’est demandé ni enregistré. Ce profil n’est pas un vrai compte client.</p></form><form class="account-card" id="registerForm"><h2>Créer un SIÈCLE ID</h2><label class="field">Nom<input name="name" required></label><label class="field">E-mail<input name="email" type="email" required></label><button class="button">Créer mon profil</button><p class="detail-note">Démonstration uniquement : nom et e-mail enregistrés dans ce navigateur. Aucun serveur, aucune authentification réelle. N’utilisez pas de données sensibles.</p></form></div><p class="status" id="accountStatus" role="status"></p>`; $('registerForm').onsubmit = e => { e.preventDefault(); const f = new FormData(e.currentTarget), u = { name: f.get('name'), email: f.get('email') }; safeSet('scl-demo-user', u); $('accountStatus').textContent = 'Profil de démonstration créé. Vous pouvez continuer avec cette adresse e-mail.'; e.currentTarget.reset(); }; $('loginForm').onsubmit = e => { e.preventDefault(); const f = new FormData(e.currentTarget), u = read('scl-demo-user', null); if (u && u.email === f.get('email')) {
        account = { name: u.name, email: u.email };
        safeSet('scl-account', account);
        renderAccount();
    }
    else
        $('accountStatus').textContent = 'Adresse inconnue. Créez d’abord un profil de démonstration.'; }; }
    // --- Pages éditoriales et formulaires de démonstration ---
    function dynamicHead(eyebrow, title, deck = '') { return `<header class="page-head"><div><span class="eyebrow">${eyebrow}</span><h1 class="chrome-text">${title}</h1></div>${deck ? `<p class="section-intro">${deck}</p>` : ''}</header>`; }
    const journalCards = [['THE WEEKLY EDIT', 'Une semaine, trois silhouettes. Notes de la maison sur les associations du moment.'], ['STORIES OF THE HOUSE', 'Rencontres, gestes d’atelier et fragments de vie parisienne.'], ['THE JOURNAL', 'Matières, volumes et idées : le vestiaire raconté de l’intérieur.'], ['FROM THE ARCHIVE', 'Une pièce, un souvenir, une nouvelle façon de la porter.']];
    const dropRoomSchedule = [
        {
            id: '01',
            title: 'DROP 01',
            dateLabel: 'VENDREDI 7 MAI 2027',
            timeLabel: '20H00 · HEURE DE PARIS',
            iso: '2027-05-07T20:00:00+02:00',
            intro: 'La première sortie issue de SIÈCLE Community Design 2027.',
            stages: [
                ['Direction créative', '08 FÉV — 07 MAR'],
                ['Prototypes & validation', '08 — 28 MAR'],
                ['Production', '29 MAR — 25 AVR'],
                ['Photos & campagne', '26 AVR — 06 MAI']
            ]
        },
        {
            id: '02',
            title: 'DROP 02',
            dateLabel: 'VENDREDI 13 AOÛT 2027',
            timeLabel: '20H00 · HEURE DE PARIS',
            iso: '2027-08-13T20:00:00+02:00',
            intro: 'Le deuxième chapitre créatif de la saison SIÈCLE Community Design.',
            stages: [
                ['Direction créative', '17 MAI — 13 JUIN'],
                ['Prototypes & validation', '14 JUIN — 04 JUIL'],
                ['Production', '05 JUIL — 01 AOÛT'],
                ['Photos & campagne', '02 — 12 AOÛT']
            ]
        },
        {
            id: '03',
            title: 'DROP 03',
            dateLabel: 'DIMANCHE 19 DÉCEMBRE 2027',
            timeLabel: '10H00 · HEURE DE PARIS',
            iso: '2027-12-19T10:00:00+01:00',
            intro: 'La troisième collection issue de Community Design, dévoilée après le Grand Show.',
            stages: [
                ['Direction créative', '09 AOÛT — 05 SEP'],
                ['Prototypes & validation', '06 SEP — 03 OCT'],
                ['Production', '04 OCT — 21 NOV'],
                ['Photos & campagne', '22 NOV — 12 DÉC']
            ],
            note: 'La collection sera présentée en avant-première lors du Grand Show · 18 DÉCEMBRE 2027.'
        },
        {
            id: '04',
            title: 'DROP 04 · GRAND SHOW',
            dateLabel: 'SAMEDI 18 DÉCEMBRE 2027',
            timeLabel: '20H00 · HEURE DE PARIS',
            iso: '2027-12-18T20:00:00+01:00',
            type: 'GRAND SHOW · ÉDITION ÉVÉNEMENTIELLE',
            intro: 'Le quatrième chapitre SIÈCLE : la grande présentation publique des collections, des silhouettes de la maison et des créations Community Design.',
            stages: [
                ['Préparation finale', '13 — 16 DÉC'],
                ['Répétitions & tests', '17 DÉC'],
                ['Défilé & présentation', '18 DÉC · 20H00'],
                ['Creator Awards & reveal', '18 DÉC · SOIRÉE']
            ],
            note: 'Édition événementielle présentée au SIÈCLE Grand Show. Elle rassemble les trois collections Community Design et le défilé SIÈCLE ; ce n’est pas une date de vente en ligne distincte.'
        }
    ];
    function dropRoomMarkup() {
        const nextDrop = dropRoomSchedule.filter(drop => Date.parse(drop.iso) > Date.now()).sort((a, b) => Date.parse(a.iso) - Date.parse(b.iso))[0];
        const nextPanel = nextDrop ? `<section class="drop-room-next" aria-label="Prochaine sortie SIÈCLE"><div class="drop-room-next-copy"><span class="drop-room-kicker">PROCHAIN CHAPITRE · 2027</span><h2>${nextDrop.title}</h2><p>${nextDrop.dateLabel} <span>·</span> ${nextDrop.timeLabel}</p><small>La date de sortie est prévisionnelle et pourra être ajustée.</small></div><div class="drop-room-count-wrap"><span class="drop-room-kicker">OUVERTURE PRÉVUE DANS</span><div class="drop-room-count" id="dropRoomCountdown" data-target="${nextDrop.iso}"><div><b id="dropRoomDays">—</b><span>JOURS</span></div><div><b id="dropRoomHours">—</b><span>HEURES</span></div><div><b id="dropRoomMinutes">—</b><span>MIN</span></div><div><b id="dropRoomSeconds">—</b><span>SEC</span></div></div></div></section>` : `<section class="drop-room-next drop-room-next-ended"><div class="drop-room-next-copy"><span class="drop-room-kicker">SAISON 2027</span><h2>Les trois chapitres sont dévoilés.</h2><p>Retrouve les prochaines annonces SIÈCLE ici.</p></div></section>`;
        const cards = dropRoomSchedule.map(drop => `<article class="drop-room-card ${drop.id === '04' ? 'drop-room-card-show' : ''}"><div class="drop-room-card-top"><span class="drop-room-number">${drop.id} / 04</span><span class="drop-room-status">${drop.id === '04' ? 'ÉDITION ÉVÉNEMENTIELLE' : 'DATE PRÉVISIONNELLE'}</span></div><div class="drop-room-card-title"><span class="eyebrow">${drop.type || 'COMMUNITY DESIGN · 2027'}</span><h3>${drop.title}</h3><p>${drop.intro}</p></div><div class="drop-room-release"><span class="drop-room-release-date">${drop.dateLabel}</span><strong>${drop.timeLabel}</strong></div><div class="drop-room-stages"><span class="drop-room-kicker">${drop.id === '04' ? 'TEMPS FORTS DU GRAND SHOW' : 'CALENDRIER DE PRÉPARATION'}</span>${drop.stages.map(([label, date]) => `<div class="drop-room-stage"><span>${label}</span><b>${date}</b></div>`).join('')}</div>${drop.note ? `<div class="drop-room-note">${drop.note}</div>` : ''}</article>`).join('');
        return `<div class="drop-room-shell">${dynamicHead('LES 4 CHAPITRES SIÈCLE · 2027', 'Drop Room.', 'Trois collections issues des sessions Community Design, puis un quatrième chapitre événementiel : le SIÈCLE Grand Show.')}${nextPanel}<section class="drop-room-list"><div class="drop-room-list-head"><div><span class="drop-room-kicker">LE PROGRAMME · 01 — 04</span><h2>Les quatre drops.</h2></div><p>Les trois premières sorties naissent des sessions Community Design. Le quatrième chapitre les réunit sur scène lors du Grand Show SIÈCLE.</p></div><div class="drop-room-grid">${cards}</div></section><section class="drop-room-footnote"><span class="drop-room-kicker">À RETENIR</span><p>Les dates de lancement et les périodes de préparation sont prévisionnelles. Le DROP 04 est une édition événementielle présentée le 18 décembre ; le lancement commercial du DROP 03 reste prévu le 19 décembre à 10h00. Les dates dépendent des validations de production, du lieu et de la logistique.</p><a class="button" href="#community-design">Découvrir Community Design ↗</a></section></div>`;
    }
    function initDropRoomCountdown() {
        const counter = $('dropRoomCountdown');
        if (!counter) return;
        if (window.sclDropRoomTimer) window.clearInterval(window.sclDropRoomTimer);
        const target = Date.parse(counter.dataset.target);
        const update = () => {
            const remaining = Math.max(0, target - Date.now());
            const days = Math.floor(remaining / 86400000);
            const hours = Math.floor((remaining % 86400000) / 3600000);
            const minutes = Math.floor((remaining % 3600000) / 60000);
            const seconds = Math.floor((remaining % 60000) / 1000);
            $('dropRoomDays').textContent = String(days).padStart(2, '0');
            $('dropRoomHours').textContent = String(hours).padStart(2, '0');
            $('dropRoomMinutes').textContent = String(minutes).padStart(2, '0');
            $('dropRoomSeconds').textContent = String(seconds).padStart(2, '0');
            if (remaining <= 0) {
                window.clearInterval(window.sclDropRoomTimer);
                window.sclDropRoomTimer = null;
            }
        };
        update();
        window.sclDropRoomTimer = window.setInterval(update, 1000);
    }
    function renderDynamic(path) { const host = $('dynamicContent'); if (window.SCLEvents?.handles(path)) { window.SCLEvents.render(host, path); return; } if (path === 'the-creators' || path === 'creator-awards') { window.SCLCreatorsPages?.render(host, path); return; } if (path === 'community-design' || path === 'design-studio') { window.SCLDesignStudio?.render(host, path); return; } if (path === 'creator-space') { window.SCLCreatorSpace?.render(host); return; } if (path === 'siecle-admin') { window.SCLAdminConsole?.render(host); return; } const templates = { journal: `${dynamicHead('La maison prend la parole', 'Le Journal.', 'The Weekly Edit, histoires de la maison, le journal et un regard vers les archives.')}<div class="tiles">${journalCards.map(([h, p]) => `<article class="tile"><h3>${h}</h3><p>${p}</p><a href="#archive">Explorer les récits ↗</a></article>`).join('')}</div>`, 'drop-room': dropRoomMarkup(), archive: `${dynamicHead('Chapitre après chapitre', 'Archive.', 'Les traces du vestiaire SIÈCLE — archive éditoriale de démonstration.')}<div class="tiles">${['Collection fondatrice · MMXXVI', 'LOOK 001 · Blue in Motion', 'Ensemble Azur · Trois pièces'].map((t, i) => `<article class="tile"><span class="eyebrow">0${i + 1} · ARCHIVE</span><h3>${t}</h3><p>Pièce de l’histoire de la maison, conservée dans les images et les silhouettes.</p><a href="${i === 1 ? '#lookbook' : '#collections'}">Revoir le chapitre ↗</a></article>`).join('')}</div>`, 'your-style': `${dynamicHead('Trouvez votre point de départ', 'Your Style.', 'Un mini-quiz éditorial pour explorer le vestiaire. Ce questionnaire n’utilise pas d’intelligence artificielle.')}<form id="styleQuiz" class="prose"><h2>Quel est votre univers ?</h2><div class="quiz-options">${['Streetwear', 'Tailoring', 'Ensembles', 'Accessoires'].map(x => `<label><input type="radio" name="universe" value="${x}" required>${x}</label>`).join('')}</div><h2>Quelle coupe vous attire ?</h2><div class="quiz-options">${['Ample', 'Structurée', 'Décontractée'].map(x => `<label><input type="radio" name="cut" value="${x}" required>${x}</label>`).join('')}</div><h2>Quelle palette ?</h2><div class="quiz-options">${['Neutres', 'Bleus', 'Contrastes'].map(x => `<label><input type="radio" name="color" value="${x}" required>${x}</label>`).join('')}</div><h2>Pour quelle occasion ?</h2><div class="quiz-options">${['Tous les jours', 'Sortie', 'Travail'].map(x => `<label><input type="radio" name="occasion" value="${x}" required>${x}</label>`).join('')}</div><p><button class="button">Voir mes pistes ↗</button></p><div id="quizResult" class="status" aria-live="polite">${quizResult}</div></form>`, community: `${dynamicHead('Les voix du vestiaire', 'Community.', 'Les avis vérifiés sont réservés aux personnes ayant effectué un achat. Aucun avis vérifié n’est affiché sur cette démo.')}<div class="prose"><section><h2>Des retours, en toute transparence.</h2><p>Nous n’affichons pas de faux témoignages. Les avis vérifiés liés à un achat ne sont pas encore disponibles sur ce site de démonstration.</p><p>Vous avez acheté une pièce ? Le dispositif de collecte des avis sera présenté ici lorsqu’il sera en place.</p></section></div>`, livraison: `${dynamicHead('Informations pratiques', 'Livraison & expédition.', 'Les modalités, zones et tarifs définitifs restent à confirmer par la maison.')}<div class="prose"><section><h2>Expédition</h2><p>Les délais de préparation, pays livrés et prestataires ne sont pas configurés. Les montants affichés sur le site sont indicatifs.</p></section><section><h2>Tarifs</h2><p>La mention de livraison offerte dès 180 € est indicative et à confirmer avant toute mise en production commerciale.</p></section></div>`, retours: `${dynamicHead('Informations pratiques', 'Retours.', 'Formulaire de démonstration — aucune demande n’est transmise.')}<form id="returnForm" class="form-grid"><label class="field">Nom<input required name="name"></label><label class="field">E-mail<input type="email" required name="email"></label><label class="field">Référence de commande<input required name="order"></label><label class="field">Motif<select name="reason"><option>Échange de taille</option><option>Retour</option><option>Autre</option></select></label><label class="field wide">Message<textarea required name="message"></textarea></label><div class="wide"><button class="button">Préparer la demande ↗</button><p class="status" id="returnStatus">Aucune politique de retour n’est encore confirmée.</p></div></form>`, faq: `${dynamicHead('Réponses utiles', 'FAQ.', 'Informations provisoires : conditions commerciales à confirmer avant toute commande réelle.')}<div class="prose">${[['Les prix sont-ils définitifs ?', caisseOuverte() ? 'Oui. Les prix affichés sont ceux qui vous seront facturés, frais de livraison indiqués séparément au paiement.' : 'Non. Ils sont indicatifs et doivent être confirmés par la maison.'], ['Puis-je payer en ligne ?', caisseOuverte() ? 'Oui. Le paiement par carte est traité par Stripe ; votre numéro de carte ne transite jamais par ce site.' : 'Non. Ce site ne traite aucun paiement réel. Le parcours de commande est une démonstration.'], ['Où est ma commande ?', 'Aucun stock, transporteur ni service de suivi n’est connecté.'], ['Comment taillent les pièces ?', 'Les tailles affichées sont indicatives. Les guides définitifs sont à confirmer.'], ['Comment vous contacter ?', 'Utilisez le formulaire de contact de démonstration. L’adresse e-mail n’est pas encore opérationnelle.']].map(([q, a]) => `<details><summary>${q}</summary><p>${a}</p></details>`).join('')}</div>`, contact: `${dynamicHead('Écrire à la maison', 'Contact.', 'Adresse de contact à confirmer. Le formulaire ci-dessous ne transmet aucune donnée.')}<form id="contactForm" class="form-grid"><label class="field">Nom<input required name="name"></label><label class="field">E-mail<input type="email" required name="email"></label><label class="field wide">Objet<input required name="subject"></label><label class="field wide">Message<textarea required name="message"></textarea></label><div class="wide"><button class="button">Préparer le message ↗</button><p class="status">E-mail de contact non configuré · Démo locale uniquement.</p><p class="status" id="contactStatus"></p></div></form>` }; host.innerHTML = templates[path] || ''; if (path === 'drop-room') initDropRoomCountdown(); if (path === 'your-style')
        $('styleQuiz').onsubmit = e => { e.preventDefault(); const f = new FormData(e.currentTarget), u = f.get('universe'); quizResult = `Piste éditoriale — ${u} · ${f.get('cut')} · ${f.get('color')} · ${f.get('occasion')}. Découvrez les pièces correspondantes dans le vestiaire. Résultat basé sur vos choix, sans IA.`; $('quizResult').textContent = quizResult + ' '; const link = document.createElement('a'); link.href = '#collections'; link.textContent = 'Explorer la sélection ↗'; $('quizResult').append(link); }; if (path === 'retours')
        $('returnForm').onsubmit = e => { e.preventDefault(); $('returnStatus').textContent = 'Formulaire de démonstration complété localement. Aucune demande transmise.'; }; if (path === 'contact')
        $('contactForm').onsubmit = e => { e.preventDefault(); $('contactStatus').textContent = 'Message préparé dans cette démo. Aucune transmission effectuée.'; }; }
    $('newsletterForm').onsubmit = e => { e.preventDefault(); e.currentTarget.innerHTML = '<span class="eyebrow">Merci, votre intérêt est noté sur cette page de démonstration.</span>'; };
    // Multilingual interface. French is the default; preference is saved locally.
    const i18n = window.SIEcleData.translations;
    // --- Traductions et direction RTL ---
    const languageNames = ['fr', 'en', 'es', 'de', 'it', 'pt', 'ar'];
    let currentLanguage = (() => { try {
        return localStorage.getItem('scl-language') || 'fr';
    }
    catch {
        return 'fr';
    } })();
    const baseNodes = new WeakMap(), baseAttrs = new WeakMap();
    function translateText(txt) { const idx = languageNames.indexOf(currentLanguage); let out = txt; for (const [from, values] of Object.entries(i18n).sort((a, b) => b[0].length - a[0].length)) {
        if (from !== values[idx])
            out = out.split(from).join(values[idx]);
    } return out; }
    function applyLanguage(lang) { currentLanguage = languageNames.includes(lang) ? lang : 'fr'; safeSet('scl-language', currentLanguage); document.documentElement.lang = currentLanguage; document.documentElement.dir = currentLanguage === 'ar' ? 'rtl' : 'ltr'; document.title = ({ fr: 'SIÈCLE Paris — La forme avant tout', en: 'SIÈCLE Paris — Form before all', es: 'SIÈCLE Paris — La forma ante todo', de: 'SIÈCLE Paris — Die Form zuerst', it: 'SIÈCLE Paris — La forma prima di tutto', pt: 'SIÈCLE Paris — A forma acima de tudo', ar: 'SIÈCLE Paris — الشكل أولاً' })[currentLanguage]; const sel = $('languageSelect'); if (sel && sel.value !== currentLanguage)
        sel.value = currentLanguage; const walker = document.createTreeWalker(document.querySelector('.site'), NodeFilter.SHOW_TEXT); const nodes = []; while (walker.nextNode())
        nodes.push(walker.currentNode); for (const n of nodes) {
        if (!baseNodes.has(n))
            baseNodes.set(n, n.nodeValue);
        n.nodeValue = translateText(baseNodes.get(n));
    } document.querySelectorAll('[placeholder],[aria-label]').forEach(el => ['placeholder', 'aria-label'].forEach(a => { if (!el.hasAttribute(a))
        return; let m = baseAttrs.get(el); if (!m) {
        m = {};
        baseAttrs.set(el, m);
    } if (m[a] === undefined)
        m[a] = el.getAttribute(a); el.setAttribute(a, translateText(m[a])); })); }
    $('languageSelect')?.addEventListener('change', e => { applyLanguage(e.target.value); const route = location.hash.slice(1); if (dynamicRoutes.includes(route))
        renderDynamic(route); if (route === 'collections')
        renderCatalog(); if (route === 'product' || route.startsWith('product-'))
        renderDetail(); if (route === 'cart')
        renderCart(); if (route === 'siecle-id')
        renderAccount(); if (route === 'lookbook')
        renderLook(); applyLanguage(currentLanguage); });
    // Une seule toile argentée sur toutes les routes, conçue pour demeurer visible sur surfaces claires.
    // --- Ambiance visuelle : particules argentées ---
    const canvas = $('particles'), ctx = canvas.getContext('2d');
    let dots = [], width, height, dpr = 1;
    function resize() { dpr = Math.min(devicePixelRatio || 1, 2); width = innerWidth; height = innerHeight; canvas.width = width * dpr; canvas.height = height * dpr; canvas.style.width = width + 'px'; canvas.style.height = height + 'px'; ctx.setTransform(dpr, 0, 0, dpr, 0, 0); dots = Array.from({ length: Math.min(100, Math.floor(width * height / 12500)) }, () => ({ x: Math.random() * width, y: Math.random() * height, r: Math.random() * 1.25 + .35, v: Math.random() * .19 + .035, a: Math.random() * .48 + .23, phase: Math.random() * 7 })); }
    function particles(t) { ctx.clearRect(0, 0, width, height); for (const p of dots) {
        p.y -= p.v;
        if (p.y < -3) {
            p.y = height + 3;
            p.x = Math.random() * width;
        }
        const a = p.a * (.58 + .42 * Math.sin(t * .001 + p.phase));
        ctx.beginPath();
        ctx.arc(p.x, p.y, p.r, 0, Math.PI * 2);
        ctx.fillStyle = `rgba(105,112,115,${a})`;
        ctx.fill();
        if (p.r > 1.05) {
            ctx.beginPath();
            ctx.moveTo(p.x - 3, p.y);
            ctx.lineTo(p.x + 3, p.y);
            ctx.strokeStyle = `rgba(117,123,126,${a * .38})`;
            ctx.stroke();
        }
    } requestAnimationFrame(particles); }
    addEventListener('resize', resize);
    resize();
    requestAnimationFrame(particles);
    // Intro de 5,6 s, une seule fois par session. Le dessin par bandes simule l’onde 3D chromée.
    // --- Introduction animée ---
    const intro = $('intro'), wave = $('introWave'), wctx = wave.getContext('2d'), logo = new Image();
    let start = 0;
    const duration = 5600;
    let introClosed = true; // Accès direct à la campagne d’accueil : pas d’écran d’attente.
    function endIntro() { if (introClosed)
        return; introClosed = true; intro.classList.add('done'); intro.setAttribute('aria-hidden', 'true'); $('skipIntro').setAttribute('tabindex', '-1'); try {
        sessionStorage.setItem('scl-intro', '1');
    }
    catch { } }
    $('skipIntro').addEventListener('click', endIntro);
    window.addEventListener('keydown', e => { if (e.key === 'Enter' && !introClosed) {
        e.preventDefault();
        endIntro();
    } });
    setTimeout(endIntro, 7000);
    function drawWave(now) { if (introClosed)
        return; if (!start)
        start = now; const progress = Math.min(1, (now - start) / duration); $('loadingFill').style.width = (progress * 100) + '%'; if (logo.complete && logo.naturalWidth) {
        const dw = Math.min(innerWidth * .28, 190), dh = dw * logo.naturalHeight / logo.naturalWidth, dpr = Math.min(devicePixelRatio || 1, 2);
        wave.width = Math.ceil(dw * dpr);
        wave.height = Math.ceil(dh * 1.55 * dpr);
        wave.style.width = dw + 'px';
        wave.style.height = dh * 1.55 + 'px';
        wctx.setTransform(dpr, 0, 0, dpr, 0, 0);
        wctx.clearRect(0, 0, dw, dh * 1.55);
        const strips = 70, sw = dw / strips, amp = (1 - progress) * Math.min(15, dh * .18), phase = (now - start) * .0018;
        for (let i = 0; i < strips; i++) {
            const a = phase - i * .12, dy = Math.sin(a) * amp, depth = Math.cos(a) * amp * .36, sx = .72 + .28 * Math.abs(Math.cos(a));
            wctx.save();
            wctx.translate(dw / 2, dh * .72 + dy + depth);
            wctx.scale(sx, 1);
            wctx.drawImage(logo, i * logo.naturalWidth / strips, 0, logo.naturalWidth / strips + 1, logo.naturalHeight, -dw / 2 + i * sw, -dh * .5, sw / sx + 1, dh);
            wctx.restore();
        }
        const shine = wctx.createLinearGradient(0, 0, dw, 0);
        shine.addColorStop(0, '#ffffff12');
        shine.addColorStop(.4, '#ffffff38');
        shine.addColorStop(.52, '#ffffffa0');
        shine.addColorStop(.7, '#ffffff35');
        shine.addColorStop(1, '#ffffff16');
        wctx.globalCompositeOperation = 'source-atop';
        wctx.fillStyle = shine;
        wctx.fillRect(0, 0, dw, dh * 1.55);
        wctx.globalCompositeOperation = 'source-over';
    } if (progress < 1)
        requestAnimationFrame(drawWave);
    else
        setTimeout(endIntro, 200); }
    logo.onload = () => { if (!introClosed)
        requestAnimationFrame(drawWave); };
    logo.onerror = endIntro;
    try {
        if (sessionStorage.getItem('scl-intro'))
            endIntro();
    }
    catch { }
    logo.src = 'assets/logo.png';
    renderHome();
    renderCount();
    go(location.hash.slice(1) || 'home', true);
    // ─── LE RETOUR DE STRIPE ─────────────────────────────────────
    //
    // C'EST ICI QUE LE PANIER SE VIDE, et nulle part ailleurs. Le vider au
    // départ vers Stripe aurait fait retrouver une boutique vide à qui
    // renonce et revient en arrière.
    //
    // CE MESSAGE N'EST PAS UNE PREUVE DE PAIEMENT. Il dit ce que le
    // navigateur a vu, rien de plus : l'adresse de retour est devinable, et
    // qui la tape à la main verra le même texte. Seul le webhook signé, reçu
    // de serveur à serveur, fait passer la commande en « payée » dans l'ERP.
    (() => {
        const etat = new URLSearchParams(location.search).get('commande');
        if (!etat)
            return;
        if (etat === 'payee') {
            cart = [];
            persist();
            renderCount();
            renderCart();
            checkoutStep = 0;
            showToast('Merci · votre paiement a été accepté. Vous recevrez un e-mail de confirmation.');
        }
        else if (etat === 'annulee') {
            showToast('Paiement annulé · votre panier est conservé.');
        }
        // L'adresse est nettoyée : sans cela, un rafraîchissement rejouerait le
        // message, et un panier rempli entre-temps serait vidé une seconde fois.
        try {
            history.replaceState(null, '', location.pathname + location.hash);
        }
        catch { }
    })();
    applyLanguage(currentLanguage);
})();
