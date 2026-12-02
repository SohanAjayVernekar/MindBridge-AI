
import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import tailwindcss from '@tailwindcss/vite'

export default defineConfig({

  plugins: [
    vue(),
    tailwindcss()
  ],

  server: {

    port: 7498,

    strictPort: true,

    proxy: {
      '/auth': {
        target: 'http://127.0.0.1:8085',
        changeOrigin: true,
      },

      '/upload': {

        target: 'http://127.0.0.1:8085',

        changeOrigin: true

      },

      '^/(documents|models|health)(/|\\?|$)': {
        target: 'http://127.0.0.1:8085',
        changeOrigin: true
      },

      '/ws': {

        target: 'ws://127.0.0.1:8085',

        ws: true

      }

    }

  }

})
