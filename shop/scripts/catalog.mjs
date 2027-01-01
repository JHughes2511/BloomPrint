// Starting catalog. `node scripts/build-data.mjs` (or `npm run data`) turns this into
// mobile/public/shop/data/products.json (static fallback) and db/seed.sql (first load of the
// database). After launch, edit products in the admin (bloomprint.org/shop/admin), not here.
const P = (name, pos) => ({ src: '/shop/img/products/' + name + '.webp', fit: 'contain', pos: pos || 'center', blend: 'multiply' });
const SIZES = ['S', 'M', 'L', 'XL'];
// Same price as Wadadli's oversized tees until the owner sets BloomPrint's prices.
const PRICE = 6000;
const OVER = ['Oversized and boxy fit', 'Dropped shoulders', 'Made in Portugal', 'Fabric: 100% organic cotton | Rib 1x1 with 5% Lycra'];
const WEIGHT = '10.4oz | Heavyweight jersey | Unisex | Pre-shrunk 0–3%';
// The Julie Mango tee's description from Wadadli, with the print's name in place of "Julie Mango".
const desc = (print) => ["A bold '" + print + "' print captures the essence of effortless style, crafted from heavyweight organic cotton and washed for a vintage effect. It is a shirt for anyone who appreciates unique, sustainable fashion. Our commitment to quality shines through in this 10.4oz cotton jersey to pay homage to basketball lovers, making this T-shirt a must-have for those who admire the artistry of basketball art."];
const tee = (key, name, print, color, imgs) => ({ key, name, price: PRICE, status: 'active', cat: 'tees', fit: 'over', swap: imgs.length > 1, imgs, desc: desc(print), details: OVER.concat(['Color: ' + color, WEIGHT]) });

// Blank fronts: renders from WATC's tee customizer (WATC makes the tees), framed exactly like the backs.
// -v2: new file names so browsers don't keep showing the first version (Cloudflare lets them cache pictures for hours).
export const products = [
  tee('angel-move', 'Angel Move T-Shirt', 'Angel Move', 'Olive Wash', [P('angel-move-front'), P('angel-move-back')]),
  tee('basketball-caviar', 'Basketball Caviar T-Shirt', 'Basketball Caviar', 'Cream', [P('caviar-front'), P('caviar-front-logo')]),
  tee('game-so-sweet', 'Game So Sweet T-Shirt, Cream', 'Game So Sweet', 'Cream', [P('sweet-cream-back'), P('sweet-cream-front-v2')]),
  tee('game-so-sweet-grey', 'Game So Sweet T-Shirt, Heather Grey', 'Game So Sweet', 'Heather Grey', [P('sweet-grey-back'), P('sweet-grey-front-v2')]),
  tee('caviar-out-the-mud', 'Caviar Out The Mud T-Shirt', 'Caviar Out The Mud', 'Cream', [P('mud-back'), P('mud-front-v2')]),
  tee('got-clamped', 'Got Clamped? T-Shirt', 'Got Clamped?', 'White', [P('clamped-back'), P('clamped-front-v2')]),
  tee('bloomberry-jam', 'Bloomberry Jam T-Shirt, Washed Grey', 'Bloomberry Jam', 'Washed Grey', [P('jam-grey-back'), P('jam-grey-front-v2')]),
  tee('bloomberry-jam-black', 'Bloomberry Jam T-Shirt, Washed Black', 'Bloomberry Jam', 'Washed Black', [P('jam-black-back'), P('jam-black-front-v2')])
].map((p, i) => Object.assign({ sizes: SIZES, sold_sizes: [], eyebrow: 'BloomPrint', weight_oz: 10, sort: i }, p));

export const content = {
  diary: [],
  community: [
    { src: '/shop/img/photos/oru.jpg', alt: 'BloomPrint coach on the court with a player' },
    { src: '/shop/img/photos/defense.jpg', alt: 'One-on-one defense drill' },
    { src: '/shop/img/photos/contest.jpg', alt: 'Contesting a shot with a pad' },
    { src: '/shop/img/photos/dribble.jpg', alt: 'Dribbling drill' },
    { src: '/shop/img/photos/look-up.jpg', alt: 'Watching the ball' },
    { src: '/shop/img/photos/drive.jpg', alt: 'Driving past a defender' }
  ],
  handles: []
};

export const config = {
  zelle: { name: 'BloomPrint', handle: '' },
  // Pickup place is a placeholder until the owner sets it in the admin (Settings).
  shipping: { flat_cents: 800, free_over_cents: 0, pickup: true, pickup_note: 'Pickup location to be announced. We\'ll email you when your order is ready. Bring your order code.' },
  points: { signup_bonus: 50, earn_per_dollar: 1, w_per_dollar: 20 },
  tax_bps: 0,
  hold_hours: 48,
  instagram: '',
  policy: [
    'This item ships Standard Ground via FedEx or UPS, based on delivery location, with an estimated shipping time of 3–5 business days. DHL or USPS final delivery, where applicable, is estimated to arrive in 5–10 business days. In rare cases, delays at the warehouse or carrier can extend that timeframe.',
    'Expedited shipping: some items may need additional processing time and might not meet the holiday cutoff, even with expedited shipping. Any specific shipping disclaimers will be noted on the product page.',
    'Made-to-order: products ship based on the production timeframe stated on the product page.',
    'Returns: we offer a 30-day return window for eligible merchandise. Exclusions apply. Refunds are issued as a BloomPrint e-gift card for use on bloomprint.org/shop, excluding the original shipping cost. An $8 restocking fee is deducted from your refund. Items marked Final Sale are non-refundable.'
  ]
};
