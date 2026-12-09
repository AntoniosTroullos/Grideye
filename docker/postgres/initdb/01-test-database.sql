-- Runs once, when the db container creates its data volume.
-- The app uses "grideye" (POSTGRES_DB). pytest in the api container rebuilds "grideye_test" (TEST_DATABASE_URL).
CREATE DATABASE grideye_test OWNER grideye;
