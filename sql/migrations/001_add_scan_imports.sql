-- Migration 001: screenshot imports
--
-- Adds the scan_imports table used by the "Scan a screenshot" feature.
-- Safe on a database that already holds subscriptions: it only adds, and
-- re-running it does nothing.
--
--   mysql -u root -p subscription_management < sql/migrations/001_add_scan_imports.sql
--
-- A fresh database does not need this file; sql/schema.sql already has the
-- table. Running both is harmless.

USE subscription_management;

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
CREATE TABLE IF NOT EXISTS scan_imports (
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
