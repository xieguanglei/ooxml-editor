import { mountSiteNav } from '../src/shared/site-nav';
import { registerPwa } from '../src/shared/pwa';
import { startReference } from './reference';

void registerPwa(mountSiteNav('reference', document.getElementById('reference-top')));

const dataBase = import.meta.env.BASE_URL + 'reference-data/';
const status = document.getElementById('status');
status.textContent = '正在加载字典索引…';
status.hidden = false;

async function loadReference() {
  try {
    const response = await fetch(dataBase + 'index.json');
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    startReference(await response.json(), dataBase);
  } catch (error) {
    console.error('Failed to load reference index:', error);
    status.textContent = '无法加载字典索引，请刷新页面重试。';
  }
}

void loadReference();
