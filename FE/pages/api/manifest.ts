import type { NextApiRequest, NextApiResponse } from 'next';
import { buildWebManifest } from '../../utils/locationSlug';

// Dynamic web manifest so Add to Home Screen from /losangeles/ starts
// there, and from /admin… starts at /admin/ (scope stays "/"). Static
// start_url "/" always opened the public city home (LAF-184 / LAF-209).

export default function handler(req: NextApiRequest, res: NextApiResponse) {
  if (req.method && req.method !== 'GET' && req.method !== 'HEAD') {
    res.setHeader('Allow', 'GET, HEAD');
    res.status(405).end('Method Not Allowed');
    return;
  }

  const start =
    typeof req.query.start === 'string'
      ? req.query.start
      : Array.isArray(req.query.start)
        ? req.query.start[0]
        : '/';

  const manifest = buildWebManifest(start || '/');
  res.setHeader('Content-Type', 'application/manifest+json; charset=utf-8');
  res.setHeader('Cache-Control', 'public, max-age=300');
  res.status(200).json(manifest);
}
