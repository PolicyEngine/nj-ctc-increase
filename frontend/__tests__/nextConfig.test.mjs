import { expect, it } from 'vitest';
import nextConfig from '../next.config.mjs';

it('permanently redirects direct visits to the canonical PolicyEngine URL', async () => {
  const publicUrl = 'https://www.policyengine.org/us/nj-ctc-increase';
  const directVisit = [
    { type: 'header', key: 'x-forwarded-host', value: 'nj-ctc-increase\\.vercel\\.app' },
  ];

  expect(await nextConfig.redirects?.()).toEqual([
    {
      source: '/',
      basePath: false,
      has: directVisit,
      destination: publicUrl,
      permanent: true,
    },
    {
      source: '/',
      has: directVisit,
      destination: publicUrl,
      permanent: true,
    },
    {
      source: '/:path*',
      has: directVisit,
      destination: `${publicUrl}/:path*`,
      permanent: true,
    },
  ]);
});
