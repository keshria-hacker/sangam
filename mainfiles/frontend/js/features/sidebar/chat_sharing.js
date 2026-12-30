import { apiFetch, getApiBaseUrl } from '../../shared/http.js';
import { downloadConversationExport } from '../../shared/downloads.js';
import { getSettingsAccount } from '../../shared/settings_store.js';
import { showConfirmDialog } from '../../shared/confirm.js';
import { copyTextToClipboard } from '../../shared/utils.js';

export function openShareDialog(chatId, trigger, { messageId } = {}) {
  const dialog = document.createElement('dialog');
  dialog.className = 'file-preview-dialog chat-share-dialog';
  dialog.setAttribute('aria-labelledby', 'chatShareTitle');
  dialog.innerHTML = `
    <h2 id="chatShareTitle">${messageId ? 'Share message' : 'Share conversation'}</h2>
    ${messageId ? '' : `
    <p>The private link opens this conversation for someone who can sign in to this Sangam server.</p>
    <p>Each download contains the conversation title and full message text. JSON also includes dates and attachment references. Review it for personal or sensitive information before sharing it.</p>
    <p role="status" data-private-status></p>
    <div class="chat-share-actions">
      <button type="button" class="btn-secondary" data-copy>Copy private link</button>
      <button type="button" class="btn-secondary" data-download="markdown">Download Markdown</button>
      <button type="button" class="btn-secondary" data-download="json">Download JSON</button>
    </div>`}
    <section aria-labelledby="publicShareTitle" data-public-sharing>
      <h3 id="publicShareTitle">Public snapshot link</h3>
      <p data-public-message></p>
      <p role="status" data-public-status></p>
      <button type="button" class="btn-secondary" data-retry-share hidden>Retry checking availability</button>
      <div data-active-share hidden>
        <label for="activeChatShare">Public link</label>
        <input id="activeChatShare" class="provider-key-input" type="url" readonly>
        <p data-expiration></p>
        <div class="chat-share-actions">
          <button type="button" class="btn-secondary" data-copy-public>Copy public link</button>
          <button type="button" class="btn-secondary" data-revoke>Revoke public link</button>
        </div>
      </div>
      <button type="button" class="btn-secondary" data-review hidden>Review snapshot</button>
      <div data-share-preview hidden>
        <pre tabindex="0" role="region" aria-label="Text that will be shared" data-preview-text></pre>
        <label class="chat-share-review"><input type="checkbox" data-approval>
          I have reviewed this text and want to make it accessible to anyone with the link.
        </label>
        <div class="chat-share-actions">
          <button type="button" class="btn-primary" data-publish>Publish snapshot</button>
          <button type="button" class="btn-secondary" data-cancel-preview>Cancel review</button>
        </div>
      </div>
    </section>
    <form method="dialog"><button class="btn-secondary" data-close>Close</button></form>`;
  const find = (selector) => dialog.querySelector(selector);
  const privateStatus = find('[data-private-status]');
  const publicStatus = find('[data-public-status]');
  const publicMessage = find('[data-public-message]');
  const review = find('[data-review]');
  const approval = find('[data-approval]');
  const publish = find('[data-publish]');
  const revoke = find('[data-revoke]');
  const publicLink = find('#activeChatShare');
  const cancelPreview = find('[data-cancel-preview]');
  const copyPublic = find('[data-copy-public]');
  const retryShare = find('[data-retry-share]');
  const close = find('[data-close]');
  const lifetime = new AbortController();
  const accountSignal = getSettingsAccount()?.signal;
  const closeOnAccountChange = () => dialog.close();
  const conversationPath = `/chats/${encodeURIComponent(chatId)}`;
  function sharePath(params = {}) {
    const query = new URLSearchParams(params);
    if (messageId) query.set('message_id', messageId);
    return `${conversationPath}/share${query.size ? `?${query}` : ''}`;
  }
  let revision = null;
  let activeShareId = null;
  let busy = false;

  function setActiveShare(share) {
    activeShareId = share?.id || null;
    find('[data-active-share]').hidden = !share;
    // RI-D: getApiBaseUrl() is relative ('/api') when Sangam
    // serves its own page — the copied link must still carry
    // this server's address or it opens nowhere for the reader.
    publicLink.value = share
      ? new URL(`${getApiBaseUrl()}/chats/shared#${share.token}`, window.location.href).href
      : '';
    find('[data-expiration]').textContent = share
      ? `Expires ${new Date(share.expires_at).toLocaleString()}. Publishing a new snapshot replaces this link.`
      : '';
  }

  function resetPreview() {
    revision = null;
    approval.checked = false;
    publish.disabled = true;
    find('[data-preview-text]').textContent = '';
    find('[data-share-preview]').hidden = true;
  }

  async function act(work, { writing = false, refreshAfterConflict = false } = {}) {
    if (busy) return;
    busy = true;
    review.disabled = revoke.disabled = publish.disabled = true;
    close.disabled = cancelPreview.disabled = copyPublic.disabled = writing;
    find('[data-public-sharing]').setAttribute('aria-busy', 'true');
    let focusAfter;
    try {
      await work();
      return true;
    } catch (error) {
      if (lifetime.signal.aborted) return;
      if (error.status === 409) {
        resetPreview();
        if (refreshAfterConflict) {
          setActiveShare(null);
          retryShare.hidden = false;
        }
        focusAfter = refreshAfterConflict ? retryShare : review;
      }
      publicStatus.textContent = error.message || 'Could not complete the snapshot action.';
    } finally {
      busy = false;
      close.disabled = review.disabled = revoke.disabled = cancelPreview.disabled = copyPublic.disabled = false;
      publish.disabled = !revision || !approval.checked;
      find('[data-public-sharing]').removeAttribute('aria-busy');
      if (dialog.open) focusAfter?.focus();
    }
  }

  async function loadShare() {
    const hadRetryFocus = document.activeElement === retryShare;
    retryShare.disabled = true;
    publicStatus.textContent = 'Checking snapshot availability…';
    const loaded = await act(async () => {
      const result = await (await apiFetch(sharePath(), { signal: lifetime.signal })).json();
      publicMessage.textContent = result.available
        ? (messageId
            ? 'Anyone with the public link who can reach this server can read the selected message text for up to 24 hours. The conversation title, other messages, attachments and evidence stay private.'
            : 'Anyone with the public link who can reach this server can read the conversation title and message text for up to 24 hours. Attachments and separate evidence stay private.')
        : 'This conversation is not in a project you own, so it cannot have a public link. Move it into your project first, then share it.';
      setActiveShare(result.share);
      review.hidden = !result.available;
      publicStatus.textContent = '';
    });
    if (!dialog.open) return;
    retryShare.disabled = false;
    retryShare.hidden = loaded === true;
    if (loaded && hadRetryFocus) (review.hidden ? close : review).focus();
  }

  retryShare.addEventListener('click', loadShare);
  review.addEventListener('click', () => {
    resetPreview();
    publicStatus.textContent = 'Loading the snapshot preview…';
    void act(async () => {
      const result = await (await apiFetch(sharePath({ preview: 'true' }), { signal: lifetime.signal })).json();
      if (!result.available) throw new Error('Move this conversation into a project you own to share it.');
      revision = result.revision;
      setActiveShare(result.share);
      const transcript = find('[data-preview-text]');
      transcript.textContent = result.preview;
      find('[data-share-preview]').hidden = false;
      publicStatus.textContent = 'Review the text before publishing.';
      transcript.focus();
    });
  });
  approval.addEventListener('change', () => { publish.disabled = busy || !revision || !approval.checked; });
  cancelPreview.addEventListener('click', () => {
    resetPreview();
    publicStatus.textContent = '';
    review.focus();
  });
  publish.addEventListener('click', () => {
    if (!revision || !approval.checked) return;
    publicStatus.textContent = 'Publishing the reviewed text…';
    void act(async () => {
      const result = await (await apiFetch(sharePath(), {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ confirmed: true, revision }),
      })).json();
      setActiveShare(result.share);
      resetPreview();
      publicStatus.textContent = 'Public link published.';
      publicLink.focus();
    }, { writing: true });
  });
  revoke.addEventListener('click', async () => {
    if (!activeShareId) return;
    // SG-0384 (D-SN-2): revoking kills the published URL permanently
    // (re-publish mints a new link), so it confirms first.
    const approvedRevoke = await showConfirmDialog({
      title: 'Revoke this public link?',
      message: 'Anyone with the link will lose access. You can publish a new link later.',
      confirmLabel: 'Revoke link',
    });
    if (!approvedRevoke) return;
    publicStatus.textContent = 'Revoking the public link…';
    void act(async () => {
      await apiFetch(sharePath({ expected: activeShareId }), { method: 'DELETE' });
      setActiveShare(null);
      resetPreview();
      publicStatus.textContent = 'Public link revoked.';
      requestAnimationFrame(() => { if (dialog.open) review.focus(); });
    }, { writing: true, refreshAfterConflict: true });
  });
  copyPublic.addEventListener('click', async () => {
    try {
      await copyTextToClipboard(publicLink.value);
      publicStatus.textContent = 'Public link copied.';
    } catch {
      publicLink.select();
      publicLink.focus();
      publicStatus.textContent = 'Copy the selected public link.';
    }
  });
  find('[data-copy]')?.addEventListener('click', async () => {
    const url = new URL(window.location.pathname, window.location.origin);
    url.hash = `chat=${chatId}`;
    try {
      await copyTextToClipboard(url.href);
      privateStatus.textContent = 'Private link copied.';
    } catch {
      privateStatus.textContent = 'Could not copy the link.';
    }
  });
  const downloads = [...dialog.querySelectorAll('[data-download]')];
  for (const download of downloads) {
    download.addEventListener('click', async () => {
      if (download.hasAttribute('aria-disabled')) return;
      const format = download.dataset.download;
      const label = format === 'json' ? 'JSON' : 'Markdown';
      for (const button of downloads) button.setAttribute('aria-disabled', 'true');
      privateStatus.textContent = `Preparing ${label}…`;
      try {
        if (await downloadConversationExport(chatId, format, { signal: lifetime.signal })) {
          privateStatus.textContent = `${label} download started.`;
        }
      } catch (error) {
        if (!lifetime.signal.aborted) privateStatus.textContent = error.message || 'Export failed.';
      } finally {
        for (const button of downloads) button.removeAttribute('aria-disabled');
      }
    });
  }
  dialog.addEventListener('cancel', (event) => { if (close.disabled) event.preventDefault(); });
  dialog.addEventListener('close', () => {
    lifetime.abort();
    accountSignal?.removeEventListener('abort', closeOnAccountChange);
    dialog.remove();
    if (trigger?.isConnected) trigger.focus();
  });
  document.body.appendChild(dialog);
  dialog.showModal();
  accountSignal?.addEventListener('abort', closeOnAccountChange, { once: true });
  void loadShare();
}
