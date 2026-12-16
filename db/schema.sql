-- =====================================================================
-- Schéma de la base du support client multi-agents
-- Exécuté par data/load_olist.py (idempotent : peut être rejoué).
--
-- Conventions :
--   * Les dates Olist sont DÉCALÉES (voir simulation_params) pour que la
--     date courante du projet soit le 10/12/2026. Heure locale du Brésil.
--   * Le client est identifié par customer_unique_id (le customer_id
--     d'Olist change à chaque commande).
--   * Les agents lisent les vues v_* (état à la date courante), jamais
--     directement les tables Olist, qui contiennent aussi le « futur ».
--   * Les textes pour la recherche sémantique (avis, règles, FAQ) et leurs
--     embeddings sont dans ChromaDB (backend/base_connaissances.py), pas ici.
-- =====================================================================

-- ---------------------------------------------------------------------
-- Paramètres de simulation (date courante, décalage des dates)
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS simulation_params (
    key         text PRIMARY KEY,
    value       text NOT NULL,
    description text
);

-- « Maintenant » du point de vue du support client : la date courante simulée.
CREATE OR REPLACE FUNCTION support_now() RETURNS timestamp
LANGUAGE sql STABLE AS $$
    SELECT value::timestamp FROM simulation_params WHERE key = 'date_courante'
$$;

-- ---------------------------------------------------------------------
-- Données Olist
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS product_categories (
    category_name         text PRIMARY KEY,               -- nom portugais (clé Olist)
    category_name_english text NOT NULL,
    translation_added     boolean NOT NULL DEFAULT false  -- traduction absente d'Olist, ajoutée par nous
);

CREATE TABLE IF NOT EXISTS customers (
    customer_unique_id text PRIMARY KEY,
    zip_code_prefix    char(5) NOT NULL,   -- adresse de la commande la plus récente
    city               text NOT NULL,
    state              char(2) NOT NULL
);

CREATE TABLE IF NOT EXISTS sellers (
    seller_id       text PRIMARY KEY,
    zip_code_prefix char(5) NOT NULL,
    city            text NOT NULL,
    state           char(2) NOT NULL
);

CREATE TABLE IF NOT EXISTS products (
    product_id         text PRIMARY KEY,
    category_name      text REFERENCES product_categories (category_name),
    name_length        integer,
    description_length integer,
    photos_qty         integer,
    weight_g           integer,
    length_cm          integer,
    height_cm          integer,
    width_cm           integer
);

CREATE TABLE IF NOT EXISTS orders (
    order_id                 text PRIMARY KEY,
    customer_unique_id       text NOT NULL REFERENCES customers (customer_unique_id),
    olist_customer_id        text NOT NULL UNIQUE,  -- customer_id d'origine (un par commande)
    -- Statut FINAL dans Olist. Ce n'est pas le statut à la date courante : utiliser v_orders.
    olist_final_status       text NOT NULL,
    purchased_at             timestamp NOT NULL,
    approved_at              timestamp,
    delivered_carrier_at     timestamp,
    delivered_customer_at    timestamp,
    estimated_delivery_date  date NOT NULL,
    shipping_zip_code_prefix char(5) NOT NULL,
    shipping_city            text NOT NULL,
    shipping_state           char(2) NOT NULL,
    anomalies                text[] NOT NULL DEFAULT '{}'  -- incohérences détectées à l'import
);
CREATE INDEX IF NOT EXISTS orders_customer_idx ON orders (customer_unique_id);
CREATE INDEX IF NOT EXISTS orders_purchased_idx ON orders (purchased_at);

CREATE TABLE IF NOT EXISTS order_items (
    order_id          text NOT NULL REFERENCES orders (order_id),
    order_item_id     smallint NOT NULL,
    product_id        text NOT NULL REFERENCES products (product_id),
    seller_id         text NOT NULL REFERENCES sellers (seller_id),
    shipping_limit_at timestamp NOT NULL,
    price             numeric(10, 2) NOT NULL,
    freight_value     numeric(10, 2) NOT NULL,
    PRIMARY KEY (order_id, order_item_id)
);

CREATE TABLE IF NOT EXISTS payments (
    order_id           text NOT NULL REFERENCES orders (order_id),
    payment_sequential smallint NOT NULL,
    payment_type       text NOT NULL,
    installments       smallint NOT NULL,
    value              numeric(10, 2) NOT NULL,
    PRIMARY KEY (order_id, payment_sequential)
);

-- Ni review_id ni order_id ne sont uniques seuls dans Olist : clé composite.
CREATE TABLE IF NOT EXISTS reviews (
    review_id       text NOT NULL,
    order_id        text NOT NULL REFERENCES orders (order_id),
    score           smallint NOT NULL CHECK (score BETWEEN 1 AND 5),
    comment_title   text,
    comment_message text,   -- en portugais
    created_at      timestamp NOT NULL,
    answered_at     timestamp,
    PRIMARY KEY (review_id, order_id)
);
CREATE INDEX IF NOT EXISTS reviews_order_idx ON reviews (order_id);

-- ---------------------------------------------------------------------
-- Suivi des colis. Olist ne donne que la remise au transporteur et la
-- livraison (simulated = false) ; les étapes intermédiaires sont simulées
-- par data/simuler_suivi.py avec une graine fixe (simulated = true).
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS shipment_events (
    order_id  text NOT NULL REFERENCES orders (order_id),
    event     text NOT NULL CHECK (event IN ('remis_transporteur', 'centre_tri', 'en_transit',
                                             'centre_distribution', 'en_cours_livraison', 'livre')),
    event_at  timestamp NOT NULL,
    city      text,
    state     char(2),
    simulated boolean NOT NULL,
    PRIMARY KEY (order_id, event)
);
CREATE INDEX IF NOT EXISTS shipment_events_order_idx ON shipment_events (order_id, event_at);

-- ---------------------------------------------------------------------
-- Tables propres au support (horodatage réel : timestamptz, now())
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS conversations (
    id                 uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    customer_unique_id text REFERENCES customers (customer_unique_id),
    channel            text NOT NULL DEFAULT 'chat',
    status             text NOT NULL DEFAULT 'ouverte'
                       CHECK (status IN ('ouverte', 'escaladee', 'fermee')),
    started_at         timestamptz NOT NULL DEFAULT now(),
    closed_at          timestamptz
);
CREATE INDEX IF NOT EXISTS conversations_customer_idx ON conversations (customer_unique_id);

CREATE TABLE IF NOT EXISTS messages (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conversation_id uuid NOT NULL REFERENCES conversations (id) ON DELETE CASCADE,
    role            text NOT NULL CHECK (role IN ('client', 'assistant', 'agent_humain', 'systeme')),
    agent           text,   -- agent IA qui a produit le message (triage, commande, ...)
    content         text NOT NULL,
    intent          text,
    language        text,
    urgency         text CHECK (urgency IN ('basse', 'normale', 'haute', 'critique')),
    sentiment       text CHECK (sentiment IN ('negatif', 'neutre', 'positif')),
    created_at      timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS messages_conversation_idx ON messages (conversation_id, created_at);

CREATE TABLE IF NOT EXISTS tickets (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conversation_id uuid NOT NULL REFERENCES conversations (id),
    order_id        text REFERENCES orders (order_id),
    status          text NOT NULL DEFAULT 'ouvert'
                    CHECK (status IN ('ouvert', 'en_cours', 'resolu', 'ferme')),
    priority        text NOT NULL DEFAULT 'normale'
                    CHECK (priority IN ('basse', 'normale', 'haute', 'critique')),
    reason          text NOT NULL,
    assigned_to     text,
    created_at      timestamptz NOT NULL DEFAULT now(),
    updated_at      timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS tickets_status_idx ON tickets (status, priority);

-- Un remboursement n'est jamais décidé par un agent IA : toute décision
-- (valide / refuse) doit porter le nom de l'humain qui l'a prise.
CREATE TABLE IF NOT EXISTS refund_requests (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    order_id        text NOT NULL REFERENCES orders (order_id),
    ticket_id       uuid REFERENCES tickets (id),
    conversation_id uuid REFERENCES conversations (id),
    amount          numeric(10, 2) NOT NULL CHECK (amount > 0),
    reason          text NOT NULL,
    status          text NOT NULL DEFAULT 'en_attente'
                    CHECK (status IN ('en_attente', 'valide', 'refuse')),
    decided_by      text,
    decided_at      timestamptz,
    created_at      timestamptz NOT NULL DEFAULT now(),
    CHECK ((status = 'en_attente') = (decided_by IS NULL AND decided_at IS NULL))
);
CREATE INDEX IF NOT EXISTS refund_requests_status_idx ON refund_requests (status);

-- Règles de retour de la boutique (SIMULÉES : Olist n'en fournit pas). Inspirées du
-- Code de défense du consommateur brésilien : droit de rétractation de 7 jours pour
-- un achat en ligne (art. 49), 90 jours pour un produit durable défectueux (art. 26).
CREATE TABLE IF NOT EXISTS return_policies (
    motif       text PRIMARY KEY CHECK (motif IN ('retractation', 'defaut')),
    delai_jours integer NOT NULL CHECK (delai_jours > 0),  -- à compter de la livraison
    description text NOT NULL,
    simulated   boolean NOT NULL DEFAULT true
);
INSERT INTO return_policies (motif, delai_jours, description) VALUES
    ('retractation', 7, 'Changement d''avis, taille ou couleur qui ne convient pas : retour possible 7 jours après la livraison'),
    ('defaut', 90, 'Produit défectueux, cassé ou abîmé : retour possible 90 jours après la livraison')
ON CONFLICT (motif) DO UPDATE SET delai_jours = EXCLUDED.delai_jours, description = EXCLUDED.description;

-- ---------------------------------------------------------------------
-- Vues : état des données à la date courante (support_now())
-- Tout événement postérieur à la date courante est masqué.
-- ---------------------------------------------------------------------
DROP VIEW IF EXISTS v_orders CASCADE;
CREATE VIEW v_orders AS
WITH n AS (SELECT support_now() AS now)
SELECT
    o.order_id,
    o.customer_unique_id,
    s.status,
    o.purchased_at,
    CASE WHEN o.approved_at           <= n.now THEN o.approved_at           END AS approved_at,
    CASE WHEN o.delivered_carrier_at  <= n.now THEN o.delivered_carrier_at  END AS delivered_carrier_at,
    CASE WHEN o.delivered_customer_at <= n.now THEN o.delivered_customer_at END AS delivered_customer_at,
    o.estimated_delivery_date,
    -- > 0 : jours de retard ; <= 0 : livrée à temps / jours restants avant la date estimée
    d.delay_days,
    d.delay_days > 0 AS is_late,
    -- commande jamais terminée et passée il y a plus de 60 jours : candidate à l'escalade
    (s.status IN ('created', 'approved', 'invoiced', 'processing', 'shipped')
        AND o.purchased_at < n.now - interval '60 days') AS is_stuck,
    o.shipping_city,
    o.shipping_state,
    o.anomalies
FROM orders o
CROSS JOIN n
CROSS JOIN LATERAL (
    SELECT CASE
        WHEN o.olist_final_status IN ('canceled', 'unavailable') THEN o.olist_final_status
        WHEN o.delivered_customer_at <= n.now THEN 'delivered'
        WHEN o.delivered_carrier_at  <= n.now THEN 'shipped'
        WHEN o.olist_final_status IN ('created', 'approved', 'invoiced', 'processing') THEN o.olist_final_status
        WHEN o.approved_at <= n.now THEN 'processing'
        ELSE 'created'
    END AS status
) s
CROSS JOIN LATERAL (
    SELECT CASE
        WHEN s.status = 'delivered' THEN o.delivered_customer_at::date - o.estimated_delivery_date
        WHEN s.status IN ('canceled', 'unavailable') THEN NULL
        ELSE n.now::date - o.estimated_delivery_date
    END AS delay_days
) d
WHERE o.purchased_at <= n.now;

DROP VIEW IF EXISTS v_reviews CASCADE;
CREATE VIEW v_reviews AS
SELECT r.*
FROM reviews r
JOIN v_orders o USING (order_id)
WHERE r.created_at <= support_now();

DROP VIEW IF EXISTS v_shipment_events CASCADE;
CREATE VIEW v_shipment_events AS
SELECT e.*
FROM shipment_events e
WHERE e.event_at <= support_now();

-- Dates d'origine (2016–2018) pour le modèle de prédiction du retard :
-- le décalage déplace la saisonnalité, il faut donc les vraies dates.
DROP VIEW IF EXISTS v_orders_original_dates CASCADE;
CREATE VIEW v_orders_original_dates AS
WITH s AS (
    SELECT make_interval(days => value::int) AS shift
    FROM simulation_params WHERE key = 'decalage_jours'
)
SELECT
    o.order_id,
    o.olist_final_status,
    o.purchased_at          - s.shift AS purchased_at,
    o.approved_at           - s.shift AS approved_at,
    o.delivered_carrier_at  - s.shift AS delivered_carrier_at,
    o.delivered_customer_at - s.shift AS delivered_customer_at,
    (o.estimated_delivery_date - s.shift)::date AS estimated_delivery_date,
    o.shipping_state
FROM orders o CROSS JOIN s;
