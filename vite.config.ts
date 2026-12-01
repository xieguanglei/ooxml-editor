import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig({
  plugins: [react()],
  base: '/ooxml-editor/',
  build: {
    rollupOptions: {
      input: ['index.html', 'reference/index.html'],
    },
  },
})
