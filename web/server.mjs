import http from 'node:http'
import { readFile } from 'node:fs/promises'
import { extname } from 'node:path'
const types = {
  '.js': 'text/javascript',
  '.css': 'text/css',
  '.html': 'text/html',
  '.woff2': 'font/woff2',
}
http
  .createServer(async (req, res) => {
    if (req.method !== 'GET') {
      res.writeHead(405).end()
      return
    }
    if (req.url.startsWith('/api/')) {
      const upstream = http.get(
        { host: 'api', port: 8000, path: req.url, timeout: 40000 },
        (r) => {
          res.writeHead(r.statusCode, {
            'Content-Type': 'application/json',
            'Cache-Control': 'no-store',
          })
          r.pipe(res)
        },
      )
      upstream.on('timeout', () => upstream.destroy())
      upstream.on('error', () => res.writeHead(502).end())
      return
    }
    const p = req.url.split('?')[0]
    const asset = /^\/assets\/[a-zA-Z0-9._-]+$/.test(p)
    if (!asset && p !== '/') {
      res.writeHead(404).end()
      return
    }
    const name = asset ? p : '/index.html'
    try {
      const data = await readFile('dist' + name)
      res.writeHead(200, {
        'Content-Type': types[extname(name)] || 'application/octet-stream',
        'Cache-Control': asset
          ? 'public, max-age=31536000, immutable'
          : 'no-cache',
      })
      res.end(data)
    } catch {
      res.writeHead(404).end()
    }
  })
  .listen(5173, '0.0.0.0')
