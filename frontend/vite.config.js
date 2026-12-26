import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig({
  plugins: [react()],
  // Tests expect the default address, whatever frontend/.env says.
  test: { env: { VITE_API_URL: 'http://localhost:8000' } },
})
