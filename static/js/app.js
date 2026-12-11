/* 智慧停车管理系统 - 前端公共脚本 */
(function () {
  const SP = {};

  SP.csrf = function () {
    const match = document.cookie.match(/(?:^|;\s*)csrftoken=([^;]+)/);
    return match ? decodeURIComponent(match[1]) : '';
  };

  SP.toast = function (message, type, timeout) {
    const stack = document.getElementById('toastStack');
    if (!stack) return;
    const el = document.createElement('div');
    el.className = 'sp-toast ' + (type || 'success');
    el.textContent = message;
    stack.appendChild(el);
    setTimeout(function () {
      el.style.transition = 'opacity .25s, transform .25s';
      el.style.opacity = '0';
      el.style.transform = 'translateX(16px)';
      setTimeout(function () { el.remove(); }, 260);
    }, timeout || 3600);
  };

  function buildBody(data) {
    if (data instanceof FormData) return data;
    const form = new FormData();
    Object.keys(data || {}).forEach(function (key) {
      const value = data[key];
      if (value === undefined || value === null) return;
      if (value instanceof File || value instanceof Blob) {
        form.append(key, value);
      } else {
        form.append(key, value);
      }
    });
    return form;
  }

  SP.post = function (url, data) {
    return fetch(url, {
      method: 'POST',
      headers: {
        'X-Requested-With': 'XMLHttpRequest',
        'X-CSRFToken': SP.csrf(),
        Accept: 'application/json'
      },
      body: buildBody(data)
    })
      .then(function (response) {
        if (!response.ok) {
          throw new Error('服务器返回 ' + response.status + '，请稍后重试。');
        }
        return response.json().catch(function () {
          throw new Error('服务器响应格式异常。');
        });
      })
      .then(function (payload) {
        if (payload && payload.login_required) {
          window.location.href = '/login/';
        }
        return payload;
      });
  };

  SP.getJSON = function (url) {
    return fetch(url, { headers: { 'X-Requested-With': 'XMLHttpRequest', Accept: 'application/json' } })
      .then(function (response) { return response.json(); })
      .then(function (payload) {
        if (payload && payload.login_required) window.location.href = '/login/';
        return payload;
      });
  };

  SP.clearErrors = function (form) {
    if (!form) return;
    form.querySelectorAll('.is-invalid').forEach(function (el) { el.classList.remove('is-invalid'); });
    form.querySelectorAll('[data-err]').forEach(function (el) {
      el.textContent = '';
      el.classList.remove('d-block');
    });
  };

  SP.setFieldErrors = function (form, errors) {
    SP.clearErrors(form);
    if (!form || !errors) return;
    let firstField = null;
    Object.keys(errors).forEach(function (field) {
      const messages = errors[field] || [];
      if (!messages.length) return;
      if (field === 'non_field') {
        SP.toast(messages[0], 'error');
        return;
      }
      const box = form.querySelector('[data-err="' + field + '"]');
      if (box) {
        box.textContent = messages[0];
        box.classList.add('d-block');
        if (!firstField) firstField = form.querySelector('[name="' + field + '"]');
      }
      const input = form.querySelector('[name="' + field + '"]');
      if (input) input.classList.add('is-invalid');
    });
    if (firstField) {
      firstField.focus();
      if (firstField.dataset.datepicker !== undefined) firstField.showPicker && firstField.showPicker();
    }
  };

  SP.confirm = function (message) {
    return new Promise(function (resolve) {
      const modalEl = document.getElementById('confirmModal');
      if (!modalEl || typeof bootstrap === 'undefined') {
        resolve(window.confirm(message));
        return;
      }
      document.getElementById('confirmModalBody').textContent = message;
      const modal = bootstrap.Modal.getOrCreateInstance(modalEl);
      const okBtn = document.getElementById('confirmModalOk');
      let decided = false;
      const handler = function () { decided = true; resolve(true); modal.hide(); };
      okBtn.addEventListener('click', handler, { once: true });
      modalEl.addEventListener('hidden.bs.modal', function () {
        okBtn.removeEventListener('click', handler);
        if (!decided) resolve(false);
      }, { once: true });
      modal.show();
    });
  };

  SP.showDetail = function (title, html) {
    document.getElementById('detailModalTitle').textContent = title;
    document.getElementById('detailModalBody').innerHTML = html;
    bootstrap.Modal.getOrCreateInstance(document.getElementById('detailModal')).show();
  };

  SP.escape = function (text) {
    return String(text === undefined || text === null ? '' : text)
      .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  };

  SP.statusTag = function (status, label) {
    return '<span class="tag tag-' + SP.escape(status) + '">' + SP.escape(label) + '</span>';
  };

  /* 车牌实时校验（扩展功能 7） */
  SP.bindPlateValidation = function (input) {
    if (!input) return;
    const hint = input.parentElement.querySelector('[data-plate-hint]');
    let timer = null;
    input.addEventListener('input', function () {
      input.value = input.value.toUpperCase().replace(/\s/g, '');
      clearTimeout(timer);
      timer = setTimeout(function () {
        const value = input.value.trim();
        if (!value) {
          input.classList.remove('is-invalid', 'is-valid');
          if (hint) hint.textContent = '';
          return;
        }
        SP.getJSON('/api/plate/validate/?plate=' + encodeURIComponent(value))
          .then(function (res) {
            if (!res || !res.status) return;
            const data = res.data;
            input.classList.toggle('is-valid', !!data.valid);
            input.classList.toggle('is-invalid', !data.valid);
            if (hint) {
              hint.textContent = data.message || '';
              hint.className = 'form-text ' + (data.valid ? 'text-success' : 'text-danger');
            }
          });
      }, 260);
    });
  };

  /* 通用弹窗表单提交 */
  SP.submitForm = function (formId, url, options) {
    const form = document.getElementById(formId);
    if (!form) return;
    options = options || {};
    form.addEventListener('submit', function (event) {
      event.preventDefault();
      SP.clearErrors(form);
      const btn = form.querySelector('[type="submit"]');
      if (btn) btn.disabled = true;
      SP.post(url, new FormData(form))
        .then(function (res) {
          if (res.status) {
            SP.toast((res.data && res.data.message) || res.message || '操作成功');
            if (options.onSuccess) options.onSuccess(res.data || {});
          } else {
            SP.setFieldErrors(form, res.errors);
            SP.toast(res.error || '提交失败', 'error');
            if (options.onFail) options.onFail(res);
          }
        })
        .catch(function (err) { SP.toast(err.message, 'error'); })
        .finally(function () { if (btn) btn.disabled = false; });
    });
  };

  window.SP = SP;
})();
