USE subscription_management;

-- Adds two extra dummy subscriptions to every demo user.
-- Safe to rerun: each insert checks if that user already has the service.

INSERT INTO subscriptions (user_id, category_id, service_name, monthly_cost, renewal_date, payment_status, notes)
SELECT user_id, 3, 'Dropbox Plus', 999.00, DATE_ADD(CURDATE(), INTERVAL 45 DAY), 'Active', 'Cloud backup'
FROM users
WHERE email = 'student@example.com'
  AND NOT EXISTS (SELECT 1 FROM subscriptions WHERE user_id = users.user_id AND service_name = 'Dropbox Plus');

INSERT INTO subscriptions (user_id, category_id, service_name, monthly_cost, renewal_date, payment_status, notes)
SELECT user_id, 5, 'Duolingo Super', 199.00, DATE_ADD(CURDATE(), INTERVAL 16 DAY), 'Active', 'Language learning'
FROM users
WHERE email = 'student@example.com'
  AND NOT EXISTS (SELECT 1 FROM subscriptions WHERE user_id = users.user_id AND service_name = 'Duolingo Super');

INSERT INTO subscriptions (user_id, category_id, service_name, monthly_cost, renewal_date, payment_status, notes)
SELECT user_id, 1, 'Hulu', 599.00, DATE_ADD(CURDATE(), INTERVAL 19 DAY), 'Active', 'Streaming subscription'
FROM users
WHERE email = 'alex@example.com'
  AND NOT EXISTS (SELECT 1 FROM subscriptions WHERE user_id = users.user_id AND service_name = 'Hulu');

INSERT INTO subscriptions (user_id, category_id, service_name, monthly_cost, renewal_date, payment_status, notes)
SELECT user_id, 2, 'SoundCloud Go', 149.00, DATE_ADD(CURDATE(), INTERVAL 40 DAY), 'Expired', 'Old music plan'
FROM users
WHERE email = 'alex@example.com'
  AND NOT EXISTS (SELECT 1 FROM subscriptions WHERE user_id = users.user_id AND service_name = 'SoundCloud Go');

INSERT INTO subscriptions (user_id, category_id, service_name, monthly_cost, renewal_date, payment_status, notes)
SELECT user_id, 2, 'Tidal HiFi', 199.00, DATE_ADD(CURDATE(), INTERVAL 28 DAY), 'Active', 'High quality music'
FROM users
WHERE email = 'maya@gmail.com'
  AND NOT EXISTS (SELECT 1 FROM subscriptions WHERE user_id = users.user_id AND service_name = 'Tidal HiFi');

INSERT INTO subscriptions (user_id, category_id, service_name, monthly_cost, renewal_date, payment_status, notes)
SELECT user_id, 4, 'Nintendo Switch Online', 299.00, DATE_ADD(CURDATE(), INTERVAL 55 DAY), 'Active', 'Gaming membership'
FROM users
WHERE email = 'maya@gmail.com'
  AND NOT EXISTS (SELECT 1 FROM subscriptions WHERE user_id = users.user_id AND service_name = 'Nintendo Switch Online');

INSERT INTO subscriptions (user_id, category_id, service_name, monthly_cost, renewal_date, payment_status, notes)
SELECT user_id, 1, 'JioCinema Premium', 89.00, DATE_ADD(CURDATE(), INTERVAL 10 DAY), 'Active', 'Sports and movies'
FROM users
WHERE email = 'ravi@gmail.com'
  AND NOT EXISTS (SELECT 1 FROM subscriptions WHERE user_id = users.user_id AND service_name = 'JioCinema Premium');

INSERT INTO subscriptions (user_id, category_id, service_name, monthly_cost, renewal_date, payment_status, notes)
SELECT user_id, 5, 'edX Verified', 1200.00, DATE_ADD(CURDATE(), INTERVAL 70 DAY), 'Active', 'Certificate course'
FROM users
WHERE email = 'ravi@gmail.com'
  AND NOT EXISTS (SELECT 1 FROM subscriptions WHERE user_id = users.user_id AND service_name = 'edX Verified');

INSERT INTO subscriptions (user_id, category_id, service_name, monthly_cost, renewal_date, payment_status, notes)
SELECT user_id, 2, 'Amazon Music', 149.00, DATE_ADD(CURDATE(), INTERVAL 33 DAY), 'Active', 'Music bundle'
FROM users
WHERE email = 'nisha@gmail.com'
  AND NOT EXISTS (SELECT 1 FROM subscriptions WHERE user_id = users.user_id AND service_name = 'Amazon Music');

INSERT INTO subscriptions (user_id, category_id, service_name, monthly_cost, renewal_date, payment_status, notes)
SELECT user_id, 3, 'Grammarly Premium', 984.00, DATE_ADD(CURDATE(), INTERVAL 47 DAY), 'Active', 'Writing assistant'
FROM users
WHERE email = 'nisha@gmail.com'
  AND NOT EXISTS (SELECT 1 FROM subscriptions WHERE user_id = users.user_id AND service_name = 'Grammarly Premium');

INSERT INTO subscriptions (user_id, category_id, service_name, monthly_cost, renewal_date, payment_status, notes)
SELECT user_id, 1, 'MUBI', 299.00, DATE_ADD(CURDATE(), INTERVAL 26 DAY), 'Active', 'Cinema subscription'
FROM users
WHERE email = 'thanishq@gmail.com'
  AND NOT EXISTS (SELECT 1 FROM subscriptions WHERE user_id = users.user_id AND service_name = 'MUBI');

INSERT INTO subscriptions (user_id, category_id, service_name, monthly_cost, renewal_date, payment_status, notes)
SELECT user_id, 4, 'GeForce Now', 650.00, DATE_ADD(CURDATE(), INTERVAL 63 DAY), 'Cancelled', 'Cloud gaming trial'
FROM users
WHERE email = 'thanishq@gmail.com'
  AND NOT EXISTS (SELECT 1 FROM subscriptions WHERE user_id = users.user_id AND service_name = 'GeForce Now');

INSERT INTO subscriptions (user_id, category_id, service_name, monthly_cost, renewal_date, payment_status, notes)
SELECT user_id, 3, 'Adobe Express', 797.00, DATE_ADD(CURDATE(), INTERVAL 37 DAY), 'Active', 'Design tools'
FROM users
WHERE email = 'shakthy@gmail.com'
  AND NOT EXISTS (SELECT 1 FROM subscriptions WHERE user_id = users.user_id AND service_name = 'Adobe Express');

INSERT INTO subscriptions (user_id, category_id, service_name, monthly_cost, renewal_date, payment_status, notes)
SELECT user_id, 5, 'Pluralsight', 1499.00, DATE_ADD(CURDATE(), INTERVAL 80 DAY), 'Active', 'Tech learning'
FROM users
WHERE email = 'shakthy@gmail.com'
  AND NOT EXISTS (SELECT 1 FROM subscriptions WHERE user_id = users.user_id AND service_name = 'Pluralsight');

INSERT INTO payments (subscription_id, amount, payment_date, payment_status)
SELECT s.subscription_id, s.monthly_cost, DATE_SUB(CURDATE(), INTERVAL 6 DAY), s.payment_status
FROM subscriptions s
JOIN users u ON s.user_id = u.user_id
WHERE u.email IN (
    'student@example.com',
    'alex@example.com',
    'maya@gmail.com',
    'ravi@gmail.com',
    'nisha@gmail.com',
    'thanishq@gmail.com',
    'shakthy@gmail.com'
)
AND NOT EXISTS (SELECT 1 FROM payments p WHERE p.subscription_id = s.subscription_id);
