import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

export default defineConfig({
  plugins: [react()],
  define: { 'process.env.NODE_ENV': JSON.stringify('production') },
  build: {
    outDir: '../app/static/dist',
    emptyOutDir: true,
    lib: {
      entry: 'src/legacy.tsx',
      name: 'BobSimUI',
      formats: ['es'],
      fileName: () => 'study.js',
      cssFileName: 'study',
    },
  },
});
