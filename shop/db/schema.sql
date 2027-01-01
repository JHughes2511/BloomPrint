-- BloomPrint shop database (Cloudflare D1 / SQLite).
-- Apply with: npx wrangler d1 execute bloomprint-shop --remote --file=db/schema.sql

CREATE TABLE IF NOT EXISTS products (
  key TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  price_cents INTEGER NOT NULL DEFAULT 0,
  status TEXT NOT NULL DEFAULT 'active',        -- active | sold_out | coming_soon | hidden
  cat TEXT NOT NULL DEFAULT 'tees',              -- tees | hoodies | hats | denim | accessories
  fit TEXT NOT NULL DEFAULT '',                  -- over | reg | '' (picks the size chart)
  swap INTEGER NOT NULL DEFAULT 0,               -- 1 = show image 2 on hover
  sizes TEXT NOT NULL DEFAULT '[]',              -- JSON array
  sold_sizes TEXT NOT NULL DEFAULT '[]',         -- JSON array of sizes that are sold out
  eyebrow TEXT NOT NULL DEFAULT 'BloomPrint',
  description TEXT NOT NULL DEFAULT '[]',        -- JSON array of paragraphs
  details TEXT NOT NULL DEFAULT '[]',            -- JSON array of bullet points
  images TEXT NOT NULL DEFAULT '[]',             -- JSON array of {src, fit, pos, blend}
  weight_oz INTEGER NOT NULL DEFAULT 10,         -- shipping weight per item
  sort INTEGER NOT NULL DEFAULT 0,
  updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS customers (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  email TEXT NOT NULL UNIQUE,
  name TEXT NOT NULL DEFAULT '',
  marketing INTEGER NOT NULL DEFAULT 1,
  points INTEGER NOT NULL DEFAULT 0,
  bonus_given INTEGER NOT NULL DEFAULT 0,
  verified INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS points_ledger (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  customer_id INTEGER NOT NULL,
  delta INTEGER NOT NULL,
  reason TEXT NOT NULL,
  order_code TEXT,
  created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS login_codes (
  email TEXT PRIMARY KEY,
  code_hash TEXT NOT NULL,
  expires_at INTEGER NOT NULL,
  attempts INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS sessions (
  token_hash TEXT PRIMARY KEY,
  customer_id INTEGER NOT NULL,
  expires_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS orders (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  code TEXT NOT NULL UNIQUE,                     -- WAD-1001, goes in the Zelle memo
  token TEXT NOT NULL,                           -- secret for the customer's order link
  email TEXT NOT NULL,
  customer_id INTEGER,
  name TEXT NOT NULL,
  phone TEXT NOT NULL DEFAULT '',
  method TEXT NOT NULL,                          -- ship | pickup
  address TEXT NOT NULL DEFAULT '{}',            -- JSON
  items TEXT NOT NULL,                           -- JSON [{product, name, size, qty, price_cents, weight_oz}]
  subtotal_cents INTEGER NOT NULL,
  shipping_cents INTEGER NOT NULL,
  tax_cents INTEGER NOT NULL,
  discount_cents INTEGER NOT NULL DEFAULT 0,
  points_used INTEGER NOT NULL DEFAULT 0,
  points_earned INTEGER NOT NULL DEFAULT 0,
  total_cents INTEGER NOT NULL,
  status TEXT NOT NULL DEFAULT 'awaiting_payment', -- awaiting_payment | paid | shipped | ready_for_pickup | completed | cancelled | expired
  payment_ref TEXT,                              -- Zelle transaction number
  tracking_number TEXT,
  tracking_url TEXT,
  label_url TEXT,
  carrier TEXT,
  notes TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL DEFAULT (datetime('now')),
  expires_at INTEGER NOT NULL,
  paid_at TEXT,
  shipped_at TEXT
);
CREATE INDEX IF NOT EXISTS orders_status ON orders(status);
CREATE INDEX IF NOT EXISTS orders_email ON orders(email);

CREATE TABLE IF NOT EXISTS payments (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  txn TEXT UNIQUE,                               -- Zelle transaction number from the bank email
  sender TEXT NOT NULL DEFAULT '',
  amount_cents INTEGER NOT NULL,
  memo TEXT NOT NULL DEFAULT '',
  sent_on TEXT NOT NULL DEFAULT '',
  order_code TEXT,
  status TEXT NOT NULL,                          -- matched | unmatched | ignored
  note TEXT NOT NULL DEFAULT '',
  received_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS subscribers (
  email TEXT PRIMARY KEY,
  source TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS notify_requests (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  email TEXT NOT NULL,
  product TEXT NOT NULL,
  notified INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL DEFAULT (datetime('now')),
  UNIQUE(email, product)
);

CREATE TABLE IF NOT EXISTS content (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  type TEXT NOT NULL,                            -- diary | community | handle
  data TEXT NOT NULL,                            -- JSON
  sort INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS settings (
  key TEXT PRIMARY KEY,
  value TEXT NOT NULL                            -- JSON
);

CREATE TABLE IF NOT EXISTS rate_limits (
  key TEXT PRIMARY KEY,
  count INTEGER NOT NULL,
  reset_at INTEGER NOT NULL
);
