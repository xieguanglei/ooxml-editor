import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import App from './App';
import './style.css';
import { mountSiteNav } from './shared/site-nav';
import { registerPwa } from './shared/pwa';
import type { TreeNode } from './types';

let openDocument: TreeNode[] | null = null;
const nav = mountSiteNav('editor');
void registerPwa(nav, () => openDocument);

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <App onDocumentChange={(document) => { openDocument = document; }} />
  </StrictMode>
);
