// A retry is valid only for the same wire payload. Keep it in memory for
// the active error, never in another thread or in the saved draft.
export function bindTurnRetry(error, send) {
  let failed;

  function clear() {
    if (!failed) return;
    failed = undefined;
    error.replaceChildren();
    error.hidden = true;
  }

  function offer(request) {
    failed = request;
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'small ghost';
    button.textContent = '重试';
    button.onclick = event => {
      if (failed === request) send(event, request.context.next_batch, true);
    };
    error.append(button);
  }

  function matchingId(thread, value, context) {
    if (failed?.thread_id !== thread || failed.value !== value) return;
    if (JSON.stringify(context) === JSON.stringify(failed.context)) return failed.request_id;
  }

  return {offer, clear, matchingId};
}
