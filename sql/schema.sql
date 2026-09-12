CREATE DATABASE IF NOT EXISTS subscription_management;
USE subscription_management;

DROP VIEW IF EXISTS view_user_monthly_spending;
DROP VIEW IF EXISTS view_upcoming_renewals;
DROP TABLE IF EXISTS payments;
DROP TABLE IF EXISTS subscriptions;
DROP TABLE IF EXISTS categories;
DROP TABLE IF EXISTS users;

CREATE TABLE users (
    user_id INT AUTO_INCREMENT PRIMARY KEY,
    username VARCHAR(50) NOT NULL UNIQUE,
    email VARCHAR(100) NOT NULL UNIQUE,
    password_hash VARCHAR(255) NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE categories (
    category_id INT AUTO_INCREMENT PRIMARY KEY,
    category_name VARCHAR(50) NOT NULL UNIQUE,
    description VARCHAR(150)
);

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
