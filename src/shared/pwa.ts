export async function registerPwa(nav: HTMLElement, getOpenDocument: () => object | null = () => null) {
  if (!import.meta.env.PROD || !('serviceWorker' in navigator)) return;

  const workers = navigator.serviceWorker;
  const base = import.meta.env.BASE_URL;
  let previousController = workers.controller;
  let activation: { worker: ServiceWorker; document: object | null } | undefined;

  const notice = document.createElement('div');
  notice.className = 'site-update';
  notice.hidden = true;
  const status = document.createElement('span');
  status.setAttribute('role', 'status');
  const update = document.createElement('button');
  update.type = 'button';
  update.textContent = '更新并刷新';
  const later = document.createElement('button');
  later.type = 'button';
  later.textContent = '稍后';
  const reopen = document.createElement('button');
  reopen.type = 'button';
  reopen.textContent = '新版本';
  reopen.hidden = true;
  notice.append(status, update, later);
  nav.append(notice, reopen);

  function showUpdate(message: string) {
    notice.hidden = !reopen.hidden;
    status.textContent = message;
    update.disabled = false;
  }

  later.onclick = () => {
    notice.hidden = true;
    reopen.hidden = false;
    reopen.focus();
  };
  reopen.onclick = () => {
    reopen.hidden = true;
    notice.hidden = false;
    update.focus();
  };

  workers.addEventListener('controllerchange', () => {
    const controller = workers.controller;
    const hadController = previousController !== null;
    previousController = controller;
    if (!hadController || !controller) return;

    const requested = activation;
    activation = undefined;
    if (requested?.worker === controller) {
      const currentDocument = getOpenDocument();
      if (!currentDocument || currentDocument === requested.document) {
        window.location.reload();
        return;
      }
    }
    showUpdate('新版本已启用，可刷新此页面。');
  });

  let registration: ServiceWorkerRegistration;
  try {
    registration = await workers.register(base + 'sw.js', { scope: base, updateViaCache: 'none' });
  } catch (error) {
    console.warn('Could not enable OOXML offline use:', error);
    return;
  }

  function showWaitingUpdate() {
    if (registration.waiting && workers.controller) showUpdate('新版本已就绪。');
  }

  function observeInstallation() {
    const worker = registration.installing;
    worker?.addEventListener('statechange', () => {
      if (worker.state === 'installed') showWaitingUpdate();
    });
  }
  registration.addEventListener('updatefound', observeInstallation);
  observeInstallation();
  showWaitingUpdate();

  update.onclick = () => {
    const openDocument = getOpenDocument();
    if (openDocument && !window.confirm('刷新会关闭当前文档。请确认已下载需要保留的修改。现在刷新吗？')) return;

    const worker = registration.waiting;
    if (!worker) {
      window.location.reload();
      return;
    }

    activation = { worker, document: openDocument };
    update.disabled = true;
    status.textContent = '正在启用新版本…';
    worker.addEventListener('statechange', () => {
      if (worker.state === 'redundant' && activation?.worker === worker) {
        activation = undefined;
        showUpdate('更新未完成，请重试。');
      }
    });
    worker.postMessage({ type: 'SKIP_WAITING' });
  };

  let lastCheck = 0;
  function checkForUpdate() {
    const now = Date.now();
    if (!navigator.onLine || now - lastCheck < 60_000) return;
    lastCheck = now;
    void registration.update().catch(() => {});
  }
  window.addEventListener('focus', checkForUpdate);
  window.addEventListener('online', () => {
    lastCheck = 0;
    checkForUpdate();
  });
}
