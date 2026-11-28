USE subscription_management;

-- Demo data only. The categories are created by schema.sql, since the app
-- needs them whether or not this file is ever loaded.

-- Password for all demo users is: password123. The demo accounts have
-- already "seen" the first-run tour, so signing in to one goes straight to
-- the dashboard; a newly registered account still gets it.
INSERT INTO users (username, email, password_hash) VALUES
('student', 'student@example.com', 'pbkdf2:sha256:1000000$studentSalt2026$f2361fc8d333680e9a038495e14f1a11c59e92193fc09c8231ce1559368f3114'),
('alex', 'alex@example.com', 'pbkdf2:sha256:1000000$alexSalt2026$0495bb450ee1a9b86dd4fc685aebe45bbff48a3817d14f727b31385926661249'),
('maya@gmail.com', 'maya@gmail.com', 'pbkdf2:sha256:1000000$mayaSalt2026$9b5946451999b632f4edcd69fcc05db9b54164bf0e1337490d6da1142181d531'),
('ravi@gmail.com', 'ravi@gmail.com', 'pbkdf2:sha256:1000000$raviSalt2026$e4f5925d0a66bd69118822b44b4dc50d4b3bf5707807afb985543a1575f66e76'),
('nisha@gmail.com', 'nisha@gmail.com', 'pbkdf2:sha256:1000000$nishaSalt2026$4573a7395efb369f91f8818c6d263bdd6584290810eb339aa67472e5c49cfdaa'),
('thanishq@gmail.com', 'thanishq@gmail.com', 'pbkdf2:sha256:1000000$thanishqSalt2026$6f9475ce4b4fbbb6a1952b390d578b6be109649e7986a5af83e9cdc6ce17614b'),
('shakthy@gmail.com', 'shakthy@gmail.com', 'pbkdf2:sha256:1000000$shakthySalt2026$ccf0fa86b084558ebfbf4f8e58e1f09f49d936f814c6a7a143350653b909983b');

-- The demo accounts skip the first-run tour; see the comment above.
UPDATE users SET tour_completed_at = CURRENT_TIMESTAMP;

INSERT INTO subscriptions
(user_id, category_id, service_name, monthly_cost, renewal_date, payment_status, notes) VALUES
(1, 1, 'Netflix', 649.00, DATE_ADD(CURDATE(), INTERVAL 3 DAY), 'Active', 'Premium family plan'),
(1, 2, 'Spotify', 119.00, DATE_ADD(CURDATE(), INTERVAL 12 DAY), 'Active', 'Individual plan'),
(1, 1, 'Amazon Prime', 299.00, DATE_ADD(CURDATE(), INTERVAL 6 DAY), 'Active', 'Shopping and video'),
(1, 1, 'YouTube Premium', 129.00, DATE_ADD(CURDATE(), INTERVAL 21 DAY), 'Active', 'No ads'),
(1, 3, 'Notion Plus', 850.00, DATE_ADD(CURDATE(), INTERVAL 9 DAY), 'Active', 'College project notes'),
(1, 4, 'Xbox Game Pass', 549.00, DATE_SUB(CURDATE(), INTERVAL 2 DAY), 'Expired', 'Paused for exams'),
(1, 5, 'Coursera Plus', 3999.00, DATE_ADD(CURDATE(), INTERVAL 30 DAY), 'Active', 'DBMS course'),
(2, 3, 'Google One', 130.00, DATE_ADD(CURDATE(), INTERVAL 4 DAY), 'Active', 'Storage plan'),
(2, 4, 'PlayStation Plus', 499.00, DATE_ADD(CURDATE(), INTERVAL 15 DAY), 'Cancelled', 'Cancelled last month'),
(2, 5, 'Udemy Pro', 799.00, DATE_ADD(CURDATE(), INTERVAL 5 DAY), 'Active', 'Programming courses'),
(3, 1, 'Disney+ Hotstar', 299.00, DATE_ADD(CURDATE(), INTERVAL 8 DAY), 'Active', 'Annual plan split monthly'),
(3, 3, 'Canva Pro', 499.00, DATE_ADD(CURDATE(), INTERVAL 18 DAY), 'Active', 'Design projects'),
(4, 2, 'Apple Music', 99.00, DATE_ADD(CURDATE(), INTERVAL 2 DAY), 'Active', 'Student plan'),
(4, 4, 'EA Play', 315.00, DATE_ADD(CURDATE(), INTERVAL 25 DAY), 'Active', 'Gaming subscription'),
(5, 5, 'Skillshare', 650.00, DATE_ADD(CURDATE(), INTERVAL 11 DAY), 'Active', 'Creative classes'),
(5, 1, 'SonyLIV', 299.00, DATE_SUB(CURDATE(), INTERVAL 4 DAY), 'Expired', 'Renew later'),
(6, 3, 'Microsoft 365', 489.00, DATE_ADD(CURDATE(), INTERVAL 7 DAY), 'Active', 'Productivity apps'),
(6, 5, 'LinkedIn Learning', 899.00, DATE_ADD(CURDATE(), INTERVAL 22 DAY), 'Active', 'Career courses'),
(7, 1, 'Crunchyroll', 99.00, DATE_ADD(CURDATE(), INTERVAL 5 DAY), 'Active', 'Anime streaming'),
(7, 2, 'Gaana Plus', 99.00, DATE_ADD(CURDATE(), INTERVAL 13 DAY), 'Cancelled', 'Cancelled trial');

INSERT INTO subscriptions
(user_id, category_id, service_name, monthly_cost, renewal_date, payment_status, notes) VALUES
(1, 3, 'Dropbox Plus', 999.00, DATE_ADD(CURDATE(), INTERVAL 45 DAY), 'Active', 'Cloud backup'),
(1, 5, 'Duolingo Super', 199.00, DATE_ADD(CURDATE(), INTERVAL 16 DAY), 'Active', 'Language learning'),
(2, 1, 'Hulu', 599.00, DATE_ADD(CURDATE(), INTERVAL 19 DAY), 'Active', 'Streaming subscription'),
(2, 2, 'SoundCloud Go', 149.00, DATE_ADD(CURDATE(), INTERVAL 40 DAY), 'Expired', 'Old music plan'),
(3, 2, 'Tidal HiFi', 199.00, DATE_ADD(CURDATE(), INTERVAL 28 DAY), 'Active', 'High quality music'),
(3, 4, 'Nintendo Switch Online', 299.00, DATE_ADD(CURDATE(), INTERVAL 55 DAY), 'Active', 'Gaming membership'),
(4, 1, 'JioCinema Premium', 89.00, DATE_ADD(CURDATE(), INTERVAL 10 DAY), 'Active', 'Sports and movies'),
(4, 5, 'edX Verified', 1200.00, DATE_ADD(CURDATE(), INTERVAL 70 DAY), 'Active', 'Certificate course'),
(5, 2, 'Amazon Music', 149.00, DATE_ADD(CURDATE(), INTERVAL 33 DAY), 'Active', 'Music bundle'),
(5, 3, 'Grammarly Premium', 984.00, DATE_ADD(CURDATE(), INTERVAL 47 DAY), 'Active', 'Writing assistant'),
(6, 1, 'MUBI', 299.00, DATE_ADD(CURDATE(), INTERVAL 26 DAY), 'Active', 'Cinema subscription'),
(6, 4, 'GeForce Now', 650.00, DATE_ADD(CURDATE(), INTERVAL 63 DAY), 'Cancelled', 'Cloud gaming trial'),
(7, 3, 'Adobe Express', 797.00, DATE_ADD(CURDATE(), INTERVAL 37 DAY), 'Active', 'Design tools'),
(7, 5, 'Pluralsight', 1499.00, DATE_ADD(CURDATE(), INTERVAL 80 DAY), 'Active', 'Tech learning');

INSERT INTO payments (subscription_id, amount, payment_date, payment_status) VALUES
(1, 649.00, DATE_SUB(CURDATE(), INTERVAL 27 DAY), 'Active'),
(2, 119.00, DATE_SUB(CURDATE(), INTERVAL 18 DAY), 'Active'),
(3, 299.00, DATE_SUB(CURDATE(), INTERVAL 24 DAY), 'Active'),
(4, 129.00, DATE_SUB(CURDATE(), INTERVAL 9 DAY), 'Active'),
(5, 850.00, DATE_SUB(CURDATE(), INTERVAL 21 DAY), 'Active'),
(6, 549.00, DATE_SUB(CURDATE(), INTERVAL 32 DAY), 'Expired'),
(7, 3999.00, DATE_SUB(CURDATE(), INTERVAL 335 DAY), 'Active'),
(8, 130.00, DATE_SUB(CURDATE(), INTERVAL 26 DAY), 'Active'),
(9, 499.00, DATE_SUB(CURDATE(), INTERVAL 45 DAY), 'Cancelled'),
(10, 799.00, DATE_SUB(CURDATE(), INTERVAL 25 DAY), 'Active'),
(11, 299.00, DATE_SUB(CURDATE(), INTERVAL 22 DAY), 'Active'),
(12, 499.00, DATE_SUB(CURDATE(), INTERVAL 12 DAY), 'Active'),
(13, 99.00, DATE_SUB(CURDATE(), INTERVAL 28 DAY), 'Active'),
(14, 315.00, DATE_SUB(CURDATE(), INTERVAL 5 DAY), 'Active'),
(15, 650.00, DATE_SUB(CURDATE(), INTERVAL 19 DAY), 'Active'),
(16, 299.00, DATE_SUB(CURDATE(), INTERVAL 34 DAY), 'Expired'),
(17, 489.00, DATE_SUB(CURDATE(), INTERVAL 23 DAY), 'Active'),
(18, 899.00, DATE_SUB(CURDATE(), INTERVAL 8 DAY), 'Active'),
(19, 99.00, DATE_SUB(CURDATE(), INTERVAL 25 DAY), 'Active'),
(20, 99.00, DATE_SUB(CURDATE(), INTERVAL 45 DAY), 'Cancelled');

INSERT INTO payments (subscription_id, amount, payment_date, payment_status)
SELECT s.subscription_id, s.monthly_cost, DATE_SUB(CURDATE(), INTERVAL 6 DAY), s.payment_status
FROM subscriptions s
WHERE NOT EXISTS (
    SELECT 1 FROM payments p WHERE p.subscription_id = s.subscription_id
);
