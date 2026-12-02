
import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import tailwindcss from '@tailwindcss/vite'

const backendTarget = process.env.DEVASSIST_BACKEND_URL || 'http://127.0.0.1:8085'
const websocketTarget = backendTarget.replace(/^http/, 'ws')

export default defineConfig({

  plugins: [
    vue(),
    tailwindcss()
  ],

  server: {

    host: '127.0.0.1',

    port: 7498,

    strictPort: true,

    allowedHosts: process.env.CLOUDFLARE_HOST ? [process.env.CLOUDFLARE_HOST] : [],

    proxy: {
      '/auth': {
        target: backendTarget,
        changeOrigin: true,
      },

      '/upload': {

        target: backendTarget,

        changeOrigin: true

      },

      '^/(documents|models|health)(/|\\?|$)': {
        target: backendTarget,
        changeOrigin: true
      },

      '/ws': {

        target: websocketTarget,

        ws: true

      }

    }

  }

})
