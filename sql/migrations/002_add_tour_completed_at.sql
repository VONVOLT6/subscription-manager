-- Migration 002: the first-run tour
--
-- Adds users.tour_completed_at, which records when an account finished or
-- skipped the tour. Safe to run more than once: the column is only added if
-- it is missing (MySQL has no ADD COLUMN IF NOT EXISTS, so the check is done
-- by hand).
--
--   mysql -u root -p subscription_management < sql/migrations/002_add_tour_completed_at.sql
--
-- Accounts that already exist are marked as having seen it: the tour is for
-- someone new to the app, not for people who have been using it.

USE subscription_management;

SET @missing = (
    SELECT COUNT(*) = 0
    FROM information_schema.columns
    WHERE table_schema = DATABASE()
      AND table_name = 'users'
      AND column_name = 'tour_completed_at'
);

SET @statement = IF(
    @missing,
    'ALTER TABLE users ADD COLUMN tour_completed_at TIMESTAMP NULL DEFAULT NULL AFTER password_hash',
    'DO 0'
);
PREPARE add_column FROM @statement;
EXECUTE add_column;
DEALLOCATE PREPARE add_column;

UPDATE users SET tour_completed_at = CURRENT_TIMESTAMP WHERE @missing AND tour_completed_at IS NULL;
