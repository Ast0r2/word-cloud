/* 课堂快问 — student fill page. No cookies, no localStorage, no identity. */
(function () {
  'use strict';

  const form = document.getElementById('responseForm');
  const surveyCard = document.getElementById('surveyCard');
  const successPanel = document.getElementById('successPanel');
  const closedPanel = document.getElementById('closedPanel');
  const submitBtn = document.getElementById('submitBtn');
  const formError = document.getElementById('formError');
  const againBtn = document.getElementById('againBtn');
  const refreshButtons = [
    document.getElementById('refreshStatusBtn')
  ].filter(Boolean);

  refreshButtons.forEach((button) => {
    button.addEventListener('click', () => window.location.reload());
  });

  if (!form || !surveyCard) return;

  const kind = form.dataset.kind || 'text';
  const surveyId = form.dataset.surveyId || '';
  const textareas = Array.from(form.querySelectorAll('.survey-textarea'));
  const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  let submitting = false;

  function setScrollTop() {
    window.scrollTo({ top: 0, behavior: reducedMotion ? 'auto' : 'smooth' });
  }

  function updateCounter(textarea) {
    const counter = form.querySelector(`[data-count-for="${textarea.dataset.boxIndex}"]`);
    if (!counter) return;
    const used = Array.from(textarea.value).length;
    const limit = Number(textarea.getAttribute('maxlength')) || 200;
    counter.textContent = `${used} / ${limit}`;
    counter.classList.toggle('is-near-limit', used >= limit - 20);
  }

  textareas.forEach((textarea) => {
    textarea.addEventListener('input', () => updateCounter(textarea));
    updateCounter(textarea);
  });

  form.addEventListener('input', () => hideError());
  form.addEventListener('change', () => hideError());

  function showError(message, focusTarget) {
    formError.textContent = message;
    formError.hidden = false;
    if (focusTarget && typeof focusTarget.focus === 'function') {
      focusTarget.focus({ preventScroll: false });
    }
  }

  function hideError() {
    if (!formError.hidden) {
      formError.hidden = true;
      formError.textContent = '';
    }
  }

  function setSubmitting(value) {
    submitting = value;
    submitBtn.disabled = value;
    submitBtn.classList.toggle('is-loading', value);
    submitBtn.setAttribute('aria-busy', value ? 'true' : 'false');
    const label = submitBtn.querySelector('.btn-label');
    if (label) label.textContent = value ? '正在提交…' : '提交回答';
  }

  function collectPayload() {
    if (kind === 'text') {
      const values = textareas.map((textarea) => textarea.value.trim());
      if (!values.some(Boolean)) {
        return { error: '请至少在一个回答框里写下内容。', focus: textareas[0] };
      }
      return { data: { boxes: values } };
    }

    if (kind === 'single') {
      const selected = form.querySelector('input[type="radio"]:checked');
      if (!selected) {
        return {
          error: '请选择一个选项。',
          focus: form.querySelector('input[type="radio"]')
        };
      }
      return { data: { option_id: selected.value } };
    }

    const selected = Array.from(form.querySelectorAll('input[type="checkbox"]:checked'));
    if (!selected.length) {
      return {
        error: '请至少选择一个选项。',
        focus: form.querySelector('input[type="checkbox"]')
      };
    }
    return { data: { option_ids: selected.map((input) => input.value) } };
  }

  function showPanel(panel, focusPanel) {
    [surveyCard, successPanel, closedPanel].forEach((item) => {
      if (item) item.hidden = item !== panel;
    });
    setScrollTop();
    if (focusPanel && panel) {
      window.setTimeout(() => panel.focus({ preventScroll: true }), 80);
    }
  }

  function showSuccess() {
    form.reset();
    textareas.forEach(updateCounter);
    hideError();
    if (successPanel) {
      showPanel(successPanel, true);
    } else {
      window.location.reload();
    }
  }

  function showClosed() {
    if (closedPanel) {
      showPanel(closedPanel, true);
    }
  }

  async function handleSubmit(event) {
    event.preventDefault();
    if (submitting) return;
    hideError();

    const collected = collectPayload();
    if (collected.error) {
      showError(collected.error, collected.focus);
      return;
    }

    setSubmitting(true);
    try {
      const response = await fetch(`/api/surveys/${encodeURIComponent(surveyId)}/submissions`, {
        method: 'POST',
        headers: {
          'Accept': 'application/json',
          'Content-Type': 'application/json'
        },
        body: JSON.stringify(collected.data),
        cache: 'no-store',
        credentials: 'omit',
        referrerPolicy: 'no-referrer'
      });

      let data = null;
      try {
        data = await response.json();
      } catch (error) {
        data = null;
      }

      if (response.ok) {
        showSuccess();
        return;
      }

      if (response.status === 409 && data && data.code === 'closed') {
        showClosed();
        return;
      }

      const message = (data && data.error) || '提交没有成功，请稍后再试一次。';
      showError(message);
      if (textareas.length) textareas[0].focus({ preventScroll: true });
    } catch (error) {
      showError('网络似乎不太稳定，回答还没有提交成功。请检查网络后再试一次。');
    } finally {
      setSubmitting(false);
    }
  }

  form.addEventListener('submit', handleSubmit);

  if (againBtn) {
    againBtn.addEventListener('click', () => {
      hideError();
      showPanel(surveyCard, false);
      const first = form.querySelector('textarea, input');
      if (first) {
        window.setTimeout(() => first.focus({ preventScroll: true }), 60);
      }
    });
  }
})();
