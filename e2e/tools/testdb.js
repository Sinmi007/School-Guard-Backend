// Creates or drops the throwaway database `schoolguard_test` next to the main one.
// usage: node e2e/tools/testdb.js create|drop|env
//   env  prints shell exports for the test database (for `eval`); never prints the main URLs.
const { PrismaClient } = require('@prisma/client');
const { loadEnv, withDatabase } = require('./env');

const NAME = 'schoolguard_test';
const action = process.argv[2];
const env = loadEnv();

if (action === 'env') {
  const q = (s) => `'${s.replace(/'/g, "'\\''")}'`;
  process.stdout.write(
    `export DATABASE_URL=${q(withDatabase(env.DATABASE_URL, NAME))} DIRECT_URL=${q(withDatabase(env.DIRECT_URL, NAME))}\n`,
  );
  process.exit(0);
}
if (!['create', 'drop'].includes(action)) {
  console.error('usage: node e2e/tools/testdb.js create|drop|env');
  process.exit(2);
}

const admin = new PrismaClient({ datasources: { db: { url: env.DIRECT_URL } } });
(async () => {
  try {
    if (action === 'drop' || action === 'create') {
      await admin.$executeRawUnsafe(
        `SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = '${NAME}' AND pid <> pg_backend_pid()`,
      );
      await admin.$executeRawUnsafe(`DROP DATABASE IF EXISTS "${NAME}"`);
    }
    if (action === 'create') await admin.$executeRawUnsafe(`CREATE DATABASE "${NAME}"`);
    const dbs = await admin.$queryRawUnsafe(
      "SELECT datname FROM pg_database WHERE datname NOT IN ('postgres','template0','template1') ORDER BY 1",
    );
    console.log(`${action} ok; databases: ${dbs.map((d) => d.datname).join(', ')}`);
  } finally {
    await admin.$disconnect();
  }
})().catch((e) => {
  console.error(`${action} failed: ${e.message.split('\n')[0]}`);
  process.exit(1);
});
