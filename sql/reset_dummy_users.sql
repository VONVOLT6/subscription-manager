USE subscription_management;

-- This resets ONLY the demo/dummy accounts listed below.
-- Your own newly registered account is not touched unless it uses one of these exact emails.
-- Password for all dummy users: password123

SET SQL_SAFE_UPDATES = 0;

DELETE FROM users
WHERE email IN (
    'maya@example.com',
    'ravi@example.com',
    'nisha@example.com',
    'maya@gmail.com',
    'ravi@gmail.com',
    'nisha@gmail.com',
    'thanishq@gmail.com',
    'shakthy@gmail.com'
)
OR username IN (
    'maya',
    'ravi',
    'nisha',
    'maya@gmail.com',
    'ravi@gmail.com',
    'nisha@gmail.com',
    'thanishq@gmail.com',
    'shakthy@gmail.com'
);

INSERT INTO users (username, email, password_hash) VALUES
('maya@gmail.com', 'maya@gmail.com', 'pbkdf2:sha256:1000000$mayaSalt2026$9b5946451999b632f4edcd69fcc05db9b54164bf0e1337490d6da1142181d531'),
('ravi@gmail.com', 'ravi@gmail.com', 'pbkdf2:sha256:1000000$raviSalt2026$e4f5925d0a66bd69118822b44b4dc50d4b3bf5707807afb985543a1575f66e76'),
('nisha@gmail.com', 'nisha@gmail.com', 'pbkdf2:sha256:1000000$nishaSalt2026$4573a7395efb369f91f8818c6d263bdd6584290810eb339aa67472e5c49cfdaa'),
('thanishq@gmail.com', 'thanishq@gmail.com', 'pbkdf2:sha256:1000000$thanishqSalt2026$6f9475ce4b4fbbb6a1952b390d578b6be109649e7986a5af83e9cdc6ce17614b'),
('shakthy@gmail.com', 'shakthy@gmail.com', 'pbkdf2:sha256:1000000$shakthySalt2026$ccf0fa86b084558ebfbf4f8e58e1f09f49d936f814c6a7a143350653b909983b');

INSERT INTO subscriptions (user_id, category_id, service_name, monthly_cost, renewal_date, payment_status, notes)
SELECT user_id, 1, 'Disney+ Hotstar', 299.00, DATE_ADD(CURDATE(), INTERVAL 8 DAY), 'Active', 'Annual plan split monthly'
FROM users WHERE email = 'maya@gmail.com';

INSERT INTO subscriptions (user_id, category_id, service_name, monthly_cost, renewal_date, payment_status, notes)
SELECT user_id, 3, 'Canva Pro', 499.00, DATE_ADD(CURDATE(), INTERVAL 18 DAY), 'Active', 'Design projects'
FROM users WHERE email = 'maya@gmail.com';

INSERT INTO subscriptions (user_id, category_id, service_name, monthly_cost, renewal_date, payment_status, notes)
SELECT user_id, 2, 'Tidal HiFi', 199.00, DATE_ADD(CURDATE(), INTERVAL 28 DAY), 'Active', 'High quality music'
FROM users WHERE email = 'maya@gmail.com';

INSERT INTO subscriptions (user_id, category_id, service_name, monthly_cost, renewal_date, payment_status, notes)
SELECT user_id, 4, 'Nintendo Switch Online', 299.00, DATE_ADD(CURDATE(), INTERVAL 55 DAY), 'Active', 'Gaming membership'
FROM users WHERE email = 'maya@gmail.com';

INSERT INTO subscriptions (user_id, category_id, service_name, monthly_cost, renewal_date, payment_status, notes)
SELECT user_id, 2, 'Apple Music', 99.00, DATE_ADD(CURDATE(), INTERVAL 2 DAY), 'Active', 'Student plan'
FROM users WHERE email = 'ravi@gmail.com';

INSERT INTO subscriptions (user_id, category_id, service_name, monthly_cost, renewal_date, payment_status, notes)
SELECT user_id, 4, 'EA Play', 315.00, DATE_ADD(CURDATE(), INTERVAL 25 DAY), 'Active', 'Gaming subscription'
FROM users WHERE email = 'ravi@gmail.com';

INSERT INTO subscriptions (user_id, category_id, service_name, monthly_cost, renewal_date, payment_status, notes)
SELECT user_id, 1, 'JioCinema Premium', 89.00, DATE_ADD(CURDATE(), INTERVAL 10 DAY), 'Active', 'Sports and movies'
FROM users WHERE email = 'ravi@gmail.com';

INSERT INTO subscriptions (user_id, category_id, service_name, monthly_cost, renewal_date, payment_status, notes)
SELECT user_id, 5, 'edX Verified', 1200.00, DATE_ADD(CURDATE(), INTERVAL 70 DAY), 'Active', 'Certificate course'
FROM users WHERE email = 'ravi@gmail.com';

INSERT INTO subscriptions (user_id, category_id, service_name, monthly_cost, renewal_date, payment_status, notes)
SELECT user_id, 5, 'Skillshare', 650.00, DATE_ADD(CURDATE(), INTERVAL 11 DAY), 'Active', 'Creative classes'
FROM users WHERE email = 'nisha@gmail.com';

INSERT INTO subscriptions (user_id, category_id, service_name, monthly_cost, renewal_date, payment_status, notes)
SELECT user_id, 1, 'SonyLIV', 299.00, DATE_SUB(CURDATE(), INTERVAL 4 DAY), 'Expired', 'Renew later'
FROM users WHERE email = 'nisha@gmail.com';

INSERT INTO subscriptions (user_id, category_id, service_name, monthly_cost, renewal_date, payment_status, notes)
SELECT user_id, 2, 'Amazon Music', 149.00, DATE_ADD(CURDATE(), INTERVAL 33 DAY), 'Active', 'Music bundle'
FROM users WHERE email = 'nisha@gmail.com';

INSERT INTO subscriptions (user_id, category_id, service_name, monthly_cost, renewal_date, payment_status, notes)
SELECT user_id, 3, 'Grammarly Premium', 984.00, DATE_ADD(CURDATE(), INTERVAL 47 DAY), 'Active', 'Writing assistant'
FROM users WHERE email = 'nisha@gmail.com';

INSERT INTO subscriptions (user_id, category_id, service_name, monthly_cost, renewal_date, payment_status, notes)
SELECT user_id, 3, 'Microsoft 365', 489.00, DATE_ADD(CURDATE(), INTERVAL 7 DAY), 'Active', 'Productivity apps'
FROM users WHERE email = 'thanishq@gmail.com';

INSERT INTO subscriptions (user_id, category_id, service_name, monthly_cost, renewal_date, payment_status, notes)
SELECT user_id, 5, 'LinkedIn Learning', 899.00, DATE_ADD(CURDATE(), INTERVAL 22 DAY), 'Active', 'Career courses'
FROM users WHERE email = 'thanishq@gmail.com';

INSERT INTO subscriptions (user_id, category_id, service_name, monthly_cost, renewal_date, payment_status, notes)
SELECT user_id, 1, 'MUBI', 299.00, DATE_ADD(CURDATE(), INTERVAL 26 DAY), 'Active', 'Cinema subscription'
FROM users WHERE email = 'thanishq@gmail.com';

INSERT INTO subscriptions (user_id, category_id, service_name, monthly_cost, renewal_date, payment_status, notes)
SELECT user_id, 4, 'GeForce Now', 650.00, DATE_ADD(CURDATE(), INTERVAL 63 DAY), 'Cancelled', 'Cloud gaming trial'
FROM users WHERE email = 'thanishq@gmail.com';

INSERT INTO subscriptions (user_id, category_id, service_name, monthly_cost, renewal_date, payment_status, notes)
SELECT user_id, 1, 'Crunchyroll', 99.00, DATE_ADD(CURDATE(), INTERVAL 5 DAY), 'Active', 'Anime streaming'
FROM users WHERE email = 'shakthy@gmail.com';

INSERT INTO subscriptions (user_id, category_id, service_name, monthly_cost, renewal_date, payment_status, notes)
SELECT user_id, 2, 'Gaana Plus', 99.00, DATE_ADD(CURDATE(), INTERVAL 13 DAY), 'Cancelled', 'Cancelled trial'
FROM users WHERE email = 'shakthy@gmail.com';

INSERT INTO subscriptions (user_id, category_id, service_name, monthly_cost, renewal_date, payment_status, notes)
SELECT user_id, 3, 'Adobe Express', 797.00, DATE_ADD(CURDATE(), INTERVAL 37 DAY), 'Active', 'Design tools'
FROM users WHERE email = 'shakthy@gmail.com';

INSERT INTO subscriptions (user_id, category_id, service_name, monthly_cost, renewal_date, payment_status, notes)
SELECT user_id, 5, 'Pluralsight', 1499.00, DATE_ADD(CURDATE(), INTERVAL 80 DAY), 'Active', 'Tech learning'
FROM users WHERE email = 'shakthy@gmail.com';

INSERT INTO payments (subscription_id, amount, payment_date, payment_status)
SELECT s.subscription_id, s.monthly_cost, DATE_SUB(CURDATE(), INTERVAL 10 DAY), s.payment_status
FROM subscriptions s
JOIN users u ON s.user_id = u.user_id
WHERE u.email IN (
    'maya@gmail.com',
    'ravi@gmail.com',
    'nisha@gmail.com',
    'thanishq@gmail.com',
    'shakthy@gmail.com'
);

SELECT user_id, username, email
FROM users
ORDER BY user_id;

SET SQL_SAFE_UPDATES = 1;
