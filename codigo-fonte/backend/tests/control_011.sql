-- Estrutura vazia extraída de web.setup e portal.init da distribuição 0.1.1.
CREATE TABLE admins(name TEXT PRIMARY KEY,role TEXT NOT NULL,pw TEXT NOT NULL,seed BLOB NOT NULL,last_step INTEGER NOT NULL,active INTEGER NOT NULL DEFAULT 1);
CREATE TABLE sessions(id TEXT PRIMARY KEY,token TEXT UNIQUE,name TEXT REFERENCES admins(name),start INTEGER,last INTEGER,mfa INTEGER,fresh INTEGER);
CREATE TABLE attempts(bucket TEXT,at INTEGER);
CREATE INDEX attempt_time ON attempts(at);
CREATE TABLE admin_events(at INTEGER,name TEXT,action TEXT,result TEXT);
CREATE TABLE operations(actor TEXT,id TEXT,action TEXT,result TEXT,PRIMARY KEY(actor,id));
CREATE TABLE saas_schema(version INTEGER PRIMARY KEY);
CREATE TABLE saas_settings(id INTEGER PRIMARY KEY CHECK(id=1),data TEXT NOT NULL);
CREATE TABLE saas_plans(id TEXT PRIMARY KEY,data TEXT NOT NULL);
CREATE TABLE saas_companies(
 id TEXT PRIMARY KEY,slug TEXT NOT NULL UNIQUE,custom_domain TEXT UNIQUE,
 plan_id TEXT NOT NULL REFERENCES saas_plans(id),email TEXT NOT NULL,data TEXT NOT NULL,
 trial INTEGER NOT NULL CHECK(trial IN(0,1)),suspended INTEGER NOT NULL CHECK(suspended IN(0,1)),
 expires_at INTEGER NOT NULL,generation INTEGER NOT NULL,created_at INTEGER NOT NULL);
CREATE TABLE saas_integrations(
 company_id TEXT NOT NULL,provider TEXT NOT NULL,enabled INTEGER NOT NULL CHECK(enabled IN(0,1)),
 config TEXT NOT NULL,box BLOB NOT NULL,PRIMARY KEY(company_id,provider));
CREATE TABLE saas_posts(id TEXT PRIMARY KEY,company_id TEXT NOT NULL,kind TEXT NOT NULL,
 title TEXT NOT NULL,body TEXT NOT NULL,active INTEGER NOT NULL CHECK(active IN(0,1)),at INTEGER NOT NULL);
CREATE TABLE saas_tickets(id TEXT PRIMARY KEY,company_id TEXT NOT NULL REFERENCES saas_companies(id),
 title TEXT NOT NULL,status TEXT NOT NULL CHECK(status IN('open','closed')),at INTEGER NOT NULL);
CREATE TABLE saas_messages(seq INTEGER PRIMARY KEY,id TEXT NOT NULL REFERENCES saas_tickets(id),
 actor TEXT NOT NULL,body TEXT NOT NULL,at INTEGER NOT NULL);
CREATE INDEX saas_message_ticket ON saas_messages(id,seq);
CREATE TABLE saas_events(seq INTEGER PRIMARY KEY,actor TEXT NOT NULL,action TEXT NOT NULL,
 id TEXT NOT NULL,at INTEGER NOT NULL,reason TEXT NOT NULL);
CREATE TABLE saas_requests(request_id TEXT PRIMARY KEY,digest TEXT NOT NULL,result TEXT NOT NULL);
CREATE TABLE saas_fulfilled(order_id TEXT PRIMARY KEY,company_id TEXT NOT NULL,plan_id TEXT NOT NULL,
 days INTEGER NOT NULL,at INTEGER NOT NULL,expires_at INTEGER NOT NULL);
CREATE TABLE portal_schema(version INTEGER PRIMARY KEY);
CREATE TABLE portal_challenges(id TEXT PRIMARY KEY,payload BLOB,proof TEXT,expires INTEGER,tries INTEGER);
CREATE TABLE portal_users(company_id TEXT PRIMARY KEY REFERENCES saas_companies(id),username TEXT UNIQUE COLLATE NOCASE,pw TEXT,responsible TEXT,channel TEXT,contact TEXT,UNIQUE(channel,contact));
CREATE TABLE portal_sessions(token TEXT PRIMARY KEY,company_id TEXT REFERENCES portal_users(company_id),generation INTEGER,expires INTEGER);
CREATE TABLE portal_ops(company_id TEXT,rid TEXT,fp TEXT,result TEXT,PRIMARY KEY(company_id,rid));
CREATE TABLE portal_servers(company_id TEXT,id TEXT PRIMARY KEY,name TEXT,url TEXT,box BLOB,UNIQUE(company_id,name));
CREATE TABLE portal_orders(
 id TEXT PRIMARY KEY, company_id TEXT NOT NULL REFERENCES saas_companies(id),
 plan_id TEXT NOT NULL REFERENCES saas_plans(id), plan_name TEXT NOT NULL,
 amount_cents INTEGER NOT NULL CHECK(amount_cents>0), days INTEGER NOT NULL CHECK(days BETWEEN 1 AND 3660),
 cycle INTEGER NOT NULL, merchant TEXT NOT NULL, mode TEXT NOT NULL, created_at INTEGER NOT NULL,
 status TEXT NOT NULL CHECK(status IN ('creating','uncertain','pending','paid','review')),
 preference_id TEXT UNIQUE, payment_id TEXT UNIQUE, url TEXT NOT NULL DEFAULT '', paid_at INTEGER,
 UNIQUE(company_id,cycle));
CREATE TABLE portal_checkout_requests(
 company_id TEXT NOT NULL, rid TEXT NOT NULL, order_id TEXT NOT NULL REFERENCES portal_orders(id),
 PRIMARY KEY(company_id,rid));
CREATE INDEX portal_orders_tenant ON portal_orders(company_id,created_at);
CREATE TABLE portal_ai_usage(
    company_id TEXT NOT NULL REFERENCES saas_companies(id),
    rid TEXT NOT NULL, month TEXT NOT NULL, at INTEGER NOT NULL,
    provider TEXT NOT NULL, status TEXT NOT NULL CHECK(status IN ('reserved','answered','uncertain')),
    tokens INTEGER CHECK(tokens IS NULL OR tokens>=0),
    PRIMARY KEY(company_id,rid));
CREATE INDEX portal_ai_month ON portal_ai_usage(month,company_id);
