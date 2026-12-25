import process from 'node:process'
import react from '@vitejs/plugin-react'
import { defineConfig, loadEnv } from 'vite'

// Tells browsers what the built site may load and where it may connect. If a
// harmful script ever got into the page, it would not run, and could not send
// the login token to another server.
function contentSecurityPolicy(apiUrl) {
  const { origin } = new URL(apiUrl)
  const policy = [
    "default-src 'none'",
    "script-src 'self'",
    "style-src 'self' https://fonts.googleapis.com",
    'font-src https://fonts.gstatic.com',
    "img-src 'self'",
    `connect-src ${origin} ${origin.replace(/^http/, 'ws')}`,
    "base-uri 'none'",
    "form-action 'self'",
  ].join('; ')
  return {
    name: 'content-security-policy',
    apply: 'build', // the development server needs inline scripts
    transformIndexHtml: () => [{
      tag: 'meta',
      attrs: { 'http-equiv': 'Content-Security-Policy', content: policy },
      injectTo: 'head-prepend',
    }],
  }
}

// https://vite.dev/config/
export default defineConfig(({ command, mode }) => {
  const given = loadEnv(mode, import.meta.dirname, 'VITE_').VITE_API_URL
  // Render sets RENDER while it builds. A public https:// page cannot use an
  // http:// or local API, so stop here and not in every visitor's browser.
  if (command === 'build' && process.env.RENDER
    && !given?.startsWith('https://')) {
    throw new Error('Set VITE_API_URL to the https:// address of the API')
  }
  return {
    plugins: [
      react(), contentSecurityPolicy(given || 'http://127.0.0.1:8000'),
    ],
  }
})
