// Deletes throwaway e2e data from the LIVE database: only users whose email is
// <letters-or-dashes>-<digits>@example.com AND created at/after <since>, plus the
// schools they created (cascades drivers, students, buses, routes, trips…) and
// their audit rows. Real accounts never match that pattern.
// usage: node e2e/tools/cleanup.js <since ISO time | file containing it> [--apply]
// Without --apply it only lists what it would delete.
const fs = require('fs');
const { PrismaClient } = require('@prisma/client');
const { loadEnv } = require('./env');

const arg = process.argv[2];
if (!arg) {
  console.error('usage: node e2e/tools/cleanup.js <since> [--apply]');
  process.exit(2);
}
const since = new Date(fs.existsSync(arg) ? fs.readFileSync(arg, 'utf8').trim() : arg);
if (Number.isNaN(since.getTime())) {
  console.error('bad <since> time');
  process.exit(2);
}
const apply = process.argv.includes('--apply');
const TEST_EMAIL = /^[a-z-]+-\d+@example\.com$/;

const env = loadEnv();
const p = new PrismaClient({ datasources: { db: { url: env.DIRECT_URL } } });
(async () => {
  const users = (
    await p.user.findMany({
      where: { email: { endsWith: '@example.com' }, createdAt: { gte: since }, isSuperAdmin: false },
      select: {
        id: true,
        email: true,
        memberships: { select: { role: true, schoolId: true, school: { select: { name: true, createdAt: true } } } },
      },
    })
  ).filter((u) => TEST_EMAIL.test(u.email));
  const schools = new Map();
  for (const u of users)
    for (const m of u.memberships)
      if (m.role === 'MAIN_ADMIN' && m.school.createdAt >= since) schools.set(m.schoolId, m.school.name);

  console.log(`users (${users.length}): ${users.map((u) => u.email).join(', ') || '-'}`);
  console.log(`schools (${schools.size}): ${[...schools.values()].join(', ') || '-'}`);
  if (!apply) {
    console.log('dry run: add --apply to delete');
    return;
  }
  const schoolIds = [...schools.keys()];
  const userIds = users.map((u) => u.id);
  await p.$transaction(
    async (tx) => {
      await tx.auditLog.deleteMany({ where: { OR: [{ schoolId: { in: schoolIds } }, { actorId: { in: userIds } }] } });
      await tx.school.deleteMany({ where: { id: { in: schoolIds } } });
      await tx.user.deleteMany({ where: { id: { in: userIds } } });
    },
    { timeout: 60000, maxWait: 20000 },
  );
  const left = await p.user.count({ where: { id: { in: userIds } } });
  console.log(`deleted ${schoolIds.length} schools, ${userIds.length} users; leftover users=${left}`);
})()
  .catch((e) => {
    console.error(`cleanup failed: ${e.message.split('\n')[0]}`);
    process.exitCode = 1;
  })
  .finally(() => p.$disconnect());
