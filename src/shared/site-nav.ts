import './site-nav.css';

const tools = {
  editor: { path: '', label: '编辑器' },
  reference: { path: 'reference/', label: '元素字典' },
};

export function mountSiteNav(current: keyof typeof tools, parent = document.body) {
  const nav = document.createElement('nav');
  nav.className = 'site-nav';
  nav.setAttribute('aria-label', 'OOXML 工具');

  const name = document.createElement('span');
  name.className = 'site-nav-name';
  name.textContent = 'OOXML';
  nav.append(name);

  for (const [key, tool] of Object.entries(tools)) {
    const link = document.createElement('a');
    link.href = import.meta.env.BASE_URL + tool.path;
    link.textContent = tool.label;
    if (key === current) link.setAttribute('aria-current', 'page');
    if (current === 'editor' && key === 'reference') {
      link.target = '_blank';
      link.rel = 'noopener';
      link.setAttribute('aria-label', '元素字典（在新标签页打开）');
    }
    nav.append(link);
  }

  parent.prepend(nav);
  return nav;
}
