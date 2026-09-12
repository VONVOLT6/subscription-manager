USE subscription_management;

-- Run this on an existing database if you already imported schema.sql and seed.sql.
-- Password for all dummy users: password123

UPDATE users
SET username = 'maya@gmail.com', email = 'maya@gmail.com'
WHERE username = 'maya' OR email = 'maya@example.com';

UPDATE users
SET username = 'ravi@gmail.com', email = 'ravi@gmail.com'
WHERE username = 'ravi' OR email = 'ravi@example.com';

UPDATE users
SET username = 'nisha@gmail.com', email = 'nisha@gmail.com'
WHERE username = 'nisha' OR email = 'nisha@example.com';

INSERT IGNORE INTO users (username, email, password_hash) VALUES
('maya@gmail.com', 'maya@gmail.com', 'pbkdf2:sha256:1000000$mayaSalt2026$9b5946451999b632f4edcd69fcc05db9b54164bf0e1337490d6da1142181d531'),
('ravi@gmail.com', 'ravi@gmail.com', 'pbkdf2:sha256:1000000$raviSalt2026$e4f5925d0a66bd69118822b44b4dc50d4b3bf5707807afb985543a1575f66e76'),
('nisha@gmail.com', 'nisha@gmail.com', 'pbkdf2:sha256:1000000$nishaSalt2026$4573a7395efb369f91f8818c6d263bdd6584290810eb339aa67472e5c49cfdaa'),
('thanishq@gmail.com', 'thanishq@gmail.com', 'pbkdf2:sha256:1000000$thanishqSalt2026$6f9475ce4b4fbbb6a1952b390d578b6be109649e7986a5af83e9cdc6ce17614b'),
('shakthy@gmail.com', 'shakthy@gmail.com', 'pbkdf2:sha256:1000000$shakthySalt2026$ccf0fa86b084558ebfbf4f8e58e1f09f49d936f814c6a7a143350653b909983b');

INSERT INTO subscriptions (user_id, category_id, service_name, monthly_cost, renewal_date, payment_status, notes)
SELECT user_id, 1, 'Disney+ Hotstar', 299.00, DATE_ADD(CURDATE(), INTERVAL 8 DAY), 'Active', 'Annual plan split monthly'
FROM users
WHERE email = 'maya@gmail.com'
  AND NOT EXISTS (SELECT 1 FROM subscriptions WHERE user_id = users.user_id AND service_name = 'Disney+ Hotstar');

INSERT INTO subscriptions (user_id, category_id, service_name, monthly_cost, renewal_date, payment_status, notes)
SELECT user_id, 3, 'Canva Pro', 499.00, DATE_ADD(CURDATE(), INTERVAL 18 DAY), 'Active', 'Design projects'
FROM users
WHERE email = 'maya@gmail.com'
  AND NOT EXISTS (SELECT 1 FROM subscriptions WHERE user_id = users.user_id AND service_name = 'Canva Pro');

INSERT INTO subscriptions (user_id, category_id, service_name, monthly_cost, renewal_date, payment_status, notes)
SELECT user_id, 2, 'Apple Music', 99.00, DATE_ADD(CURDATE(), INTERVAL 2 DAY), 'Active', 'Student plan'
FROM users
WHERE email = 'ravi@gmail.com'
  AND NOT EXISTS (SELECT 1 FROM subscriptions WHERE user_id = users.user_id AND service_name = 'Apple Music');

INSERT INTO subscriptions (user_id, category_id, service_name, monthly_cost, renewal_date, payment_status, notes)
SELECT user_id, 4, 'EA Play', 315.00, DATE_ADD(CURDATE(), INTERVAL 25 DAY), 'Active', 'Gaming subscription'
FROM users
WHERE email = 'ravi@gmail.com'
  AND NOT EXISTS (SELECT 1 FROM subscriptions WHERE user_id = users.user_id AND service_name = 'EA Play');

INSERT INTO subscriptions (user_id, category_id, service_name, monthly_cost, renewal_date, payment_status, notes)
SELECT user_id, 5, 'Skillshare', 650.00, DATE_ADD(CURDATE(), INTERVAL 11 DAY), 'Active', 'Creative classes'
FROM users
WHERE email = 'nisha@gmail.com'
  AND NOT EXISTS (SELECT 1 FROM subscriptions WHERE user_id = users.user_id AND service_name = 'Skillshare');

INSERT INTO subscriptions (user_id, category_id, service_name, monthly_cost, renewal_date, payment_status, notes)
SELECT user_id, 1, 'SonyLIV', 299.00, DATE_SUB(CURDATE(), INTERVAL 4 DAY), 'Expired', 'Renew later'
FROM users
WHERE email = 'nisha@gmail.com'
  AND NOT EXISTS (SELECT 1 FROM subscriptions WHERE user_id = users.user_id AND service_name = 'SonyLIV');

INSERT INTO subscriptions (user_id, category_id, service_name, monthly_cost, renewal_date, payment_status, notes)
SELECT user_id, 3, 'Microsoft 365', 489.00, DATE_ADD(CURDATE(), INTERVAL 7 DAY), 'Active', 'Productivity apps'
FROM users
WHERE email = 'thanishq@gmail.com'
  AND NOT EXISTS (SELECT 1 FROM subscriptions WHERE user_id = users.user_id AND service_name = 'Microsoft 365');

INSERT INTO subscriptions (user_id, category_id, service_name, monthly_cost, renewal_date, payment_status, notes)
SELECT user_id, 5, 'LinkedIn Learning', 899.00, DATE_ADD(CURDATE(), INTERVAL 22 DAY), 'Active', 'Career courses'
FROM users
WHERE email = 'thanishq@gmail.com'
  AND NOT EXISTS (SELECT 1 FROM subscriptions WHERE user_id = users.user_id AND service_name = 'LinkedIn Learning');

INSERT INTO subscriptions (user_id, category_id, service_name, monthly_cost, renewal_date, payment_status, notes)
SELECT user_id, 1, 'Crunchyroll', 99.00, DATE_ADD(CURDATE(), INTERVAL 5 DAY), 'Active', 'Anime streaming'
FROM users
WHERE email = 'shakthy@gmail.com'
  AND NOT EXISTS (SELECT 1 FROM subscriptions WHERE user_id = users.user_id AND service_name = 'Crunchyroll');

INSERT INTO subscriptions (user_id, category_id, service_name, monthly_cost, renewal_date, payment_status, notes)
SELECT user_id, 2, 'Gaana Plus', 99.00, DATE_ADD(CURDATE(), INTERVAL 13 DAY), 'Cancelled', 'Cancelled trial'
FROM users
WHERE email = 'shakthy@gmail.com'
  AND NOT EXISTS (SELECT 1 FROM subscriptions WHERE user_id = users.user_id AND service_name = 'Gaana Plus');

INSERT INTO payments (subscription_id, amount, payment_date, payment_status)
SELECT s.subscription_id, s.monthly_cost, DATE_SUB(CURDATE(), INTERVAL 10 DAY), s.payment_status
FROM subscriptions s
JOIN users u ON s.user_id = u.user_id
WHERE u.email IN ('maya@gmail.com', 'ravi@gmail.com', 'nisha@gmail.com', 'thanishq@gmail.com', 'shakthy@gmail.com')
  AND NOT EXISTS (SELECT 1 FROM payments p WHERE p.subscription_id = s.subscription_id);
