-- Create the application user if it doesn't exist
DO
$$
BEGIN
  IF NOT EXISTS (SELECT FROM pg_user WHERE usename = 'pos') THEN
    CREATE USER pos WITH PASSWORD 'pos';
  END IF;
END
$$;

-- CREATE DATABASE cannot run inside a DO block, so emit the statement and let psql execute it.
SELECT 'CREATE DATABASE pos_erp OWNER pos'
WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'pos_erp')
\gexec

-- Grant necessary permissions
ALTER USER pos CREATEDB;
GRANT ALL PRIVILEGES ON DATABASE pos_erp TO pos;
