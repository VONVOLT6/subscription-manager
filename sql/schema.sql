CREATE DATABASE IF NOT EXISTS subscription_management;
USE subscription_management;

DROP VIEW IF EXISTS view_user_monthly_spending;
DROP VIEW IF EXISTS view_upcoming_renewals;
DROP TABLE IF EXISTS scan_imports;
DROP TABLE IF EXISTS payments;
DROP TABLE IF EXISTS subscriptions;
DROP TABLE IF EXISTS categories;
DROP TABLE IF EXISTS users;

CREATE TABLE users (
    user_id INT AUTO_INCREMENT PRIMARY KEY,
    username VARCHAR(50) NOT NULL UNIQUE,
    email VARCHAR(100) NOT NULL UNIQUE,
    password_hash VARCHAR(255) NOT NULL,
    -- When the first-run tour was finished or skipped. NULL means the account
    -- has not seen it yet, so it opens on the next visit to the dashboard.
    tour_completed_at TIMESTAMP NULL DEFAULT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE categories (
    category_id INT AUTO_INCREMENT PRIMARY KEY,
    category_name VARCHAR(50) NOT NULL UNIQUE,
    description VARCHAR(150)
);

-- Reference data, not demo data: a subscription cannot be saved without a
-- category, so every database starts with these. The demo accounts and their
-- subscriptions are separate, in seed.sql, and entirely optional.
INSERT INTO categories (category_name, description) VALUES
('Entertainment', 'Movies and streaming platforms'),
('Music', 'Music streaming services'),
('Productivity', 'Work and productivity tools'),
('Gaming', 'Gaming subscriptions and passes'),
('Education', 'Learning platforms and courses');

CREATE TABLE subscriptions (
    subscription_id INT AUTO_INCREMENT PRIMARY KEY,
    user_id INT NOT NULL,
    category_id INT NOT NULL,
    service_name VARCHAR(100) NOT NULL,
    monthly_cost DECIMAL(10,2) NOT NULL CHECK (monthly_cost >= 0),
    renewal_date DATE NOT NULL,
    payment_status ENUM('Active', 'Expired', 'Cancelled') NOT NULL DEFAULT 'Active',
    notes VARCHAR(255),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    CONSTRAINT fk_subscriptions_user
        FOREIGN KEY (user_id) REFERENCES users(user_id)
        ON DELETE CASCADE,
    CONSTRAINT fk_subscriptions_category
        FOREIGN KEY (category_id) REFERENCES categories(category_id)
        ON DELETE RESTRICT
);

CREATE TABLE payments (
    payment_id INT AUTO_INCREMENT PRIMARY KEY,
    subscription_id INT NOT NULL,
    amount DECIMAL(10,2) NOT NULL CHECK (amount >= 0),
    payment_date DATE NOT NULL,
    payment_status ENUM('Active', 'Expired', 'Cancelled') NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_payments_subscription
        FOREIGN KEY (subscription_id) REFERENCES subscriptions(subscription_id)
        ON DELETE CASCADE
);

-- Screenshot imports.
--
-- One row per image scanned, whether or not it became a subscription. It
-- exists for three reasons: to show what the OCR read if a saved figure is
-- later disputed, to recognise a screenshot that has already been imported,
-- and to measure how often the detection is actually right.
--
-- Deliberately NOT stored: the image itself, and the OCR text. A billing
-- screenshot can carry the last four digits of a card, a postal address and
-- an email address, none of which this application needs once the fields have
-- been read. Only the detected values and a hash of the bytes are kept.
--
-- subscription_id stays NULL until the review form is saved, and uses
-- ON DELETE SET NULL rather than CASCADE: deleting a subscription should not
-- erase the record of where its numbers came from.
CREATE TABLE scan_imports (
    scan_id INT AUTO_INCREMENT PRIMARY KEY,
    user_id INT NOT NULL,
    subscription_id INT NULL,
    image_sha256 CHAR(64) NOT NULL,
    ocr_engine VARCHAR(60) NOT NULL,
    detected_service VARCHAR(100),
    detected_amount DECIMAL(10,2),
    detected_currency VARCHAR(3),
    detected_period VARCHAR(16),
    detected_renewal_date DATE,
    detected_status ENUM('Active', 'Expired', 'Cancelled'),
    fields_found TINYINT UNSIGNED NOT NULL DEFAULT 0,
    accepted BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    -- Listing one user's scans, newest first.
    KEY idx_scan_imports_user (user_id, created_at),
    -- Finding a repeat upload. Not UNIQUE on purpose: re-scanning an image is
    -- allowed, and the user is told about the earlier import rather than
    -- blocked, since the first attempt may have been abandoned.
    KEY idx_scan_imports_image (user_id, image_sha256),
    CONSTRAINT fk_scan_imports_user
        FOREIGN KEY (user_id) REFERENCES users(user_id)
        ON DELETE CASCADE,
    CONSTRAINT fk_scan_imports_subscription
        FOREIGN KEY (subscription_id) REFERENCES subscriptions(subscription_id)
        ON DELETE SET NULL
);

CREATE INDEX idx_subscriptions_user ON subscriptions(user_id);
CREATE INDEX idx_subscriptions_category ON subscriptions(category_id);
CREATE INDEX idx_subscriptions_renewal_date ON subscriptions(renewal_date);
CREATE INDEX idx_payments_subscription ON payments(subscription_id);

CREATE VIEW view_user_monthly_spending AS
SELECT
    u.user_id,
    u.username,
    COUNT(s.subscription_id) AS active_subscription_count,
    COALESCE(SUM(s.monthly_cost), 0) AS monthly_spending
FROM users u
LEFT JOIN subscriptions s
    ON u.user_id = s.user_id
   AND s.payment_status = 'Active'
GROUP BY u.user_id, u.username;

CREATE VIEW view_upcoming_renewals AS
SELECT
    s.subscription_id,
    u.username,
    s.service_name,
    c.category_name,
    s.monthly_cost,
    s.renewal_date,
    DATEDIFF(s.renewal_date, CURDATE()) AS days_remaining
FROM subscriptions s
JOIN users u ON s.user_id = u.user_id
JOIN categories c ON s.category_id = c.category_id
WHERE s.payment_status = 'Active'
  AND s.renewal_date BETWEEN CURDATE() AND DATE_ADD(CURDATE(), INTERVAL 7 DAY);
