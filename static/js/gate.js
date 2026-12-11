/* 出入口抓拍识别工作台脚本（进场 / 出场共用） */
(function () {
  const state = {
    stream: null,
    blob: null,
    captureName: '',
    confidence: 0,
    busy: false,
    config: null
  };

  const el = {};

  function cache() {
    el.video = document.getElementById('video');
    el.canvas = document.getElementById('canvas');
    el.preview = document.getElementById('preview');
    el.placeholder = document.getElementById('camPlaceholder');
    el.btnCamera = document.getElementById('btnCamera');
    el.btnCapture = document.getElementById('btnCapture');
    el.btnUpload = document.getElementById('btnUpload');
    el.fileInput = document.getElementById('fileInput');
    el.btnReset = document.getElementById('btnReset');
    el.resultPlate = document.getElementById('resultPlate');
    el.resultConfidence = document.getElementById('resultConfidence');
    el.resultElapsed = document.getElementById('resultElapsed');
    el.resultMessage = document.getElementById('resultMessage');
    el.resultImage = document.getElementById('resultImage');
    el.plateInput = document.getElementById('plateInput');
    el.plateHint = document.getElementById('plateHint');
    el.btnConfirm = document.getElementById('btnConfirm');
    el.entryTime = document.getElementById('entryTime');
    el.feeBox = document.getElementById('feeBox');
    el.summaryBox = document.getElementById('summaryBox');
    el.availableBadge = document.getElementById('availableBadge');
  }

  function setBusy(busy, text) {
    state.busy = busy;
    [el.btnCapture, el.btnConfirm, el.btnUpload].forEach(function (btn) {
      if (btn) btn.disabled = busy;
    });
    if (el.btnCapture) {
      el.btnCapture.dataset.original = el.btnCapture.dataset.original || el.btnCapture.innerHTML;
      el.btnCapture.innerHTML = busy ? (text || '处理中…') : el.btnCapture.dataset.original;
    }
    document.body.classList.toggle('sp-loading', busy);
  }

  async function startCamera() {
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      SP.toast('当前浏览器不支持摄像头调用，请使用 Chrome/Edge 并通过 127.0.0.1 访问。', 'error');
      return;
    }
    try {
      state.stream = await navigator.mediaDevices.getUserMedia({
        video: { width: { ideal: 1280 }, height: { ideal: 720 }, facingMode: 'environment' },
        audio: false
      });
      el.video.srcObject = state.stream;
      await el.video.play();
      el.video.classList.remove('d-none');
      el.placeholder.classList.add('d-none');
      el.btnCapture.disabled = false;
      SP.toast('摄像头已就绪，将车头对准取景框后点击抓拍');
    } catch (err) {
      SP.toast('无法开启摄像头：' + err.message + '。可点击“上传图片”选择照片识别。', 'error');
    }
  }

  function stopCamera() {
    if (state.stream) {
      state.stream.getTracks().forEach(function (track) { track.stop(); });
      state.stream = null;
    }
  }

  function captureFrame() {
    if (!state.stream) {
      SP.toast('请先开启摄像头，或使用上传图片方式。', 'warn');
      return;
    }
    const width = el.video.videoWidth || 1280;
    const height = el.video.videoHeight || 720;
    el.canvas.width = width;
    el.canvas.height = height;
    el.canvas.getContext('2d').drawImage(el.video, 0, 0, width, height);
    el.canvas.toBlob(function (blob) {
      state.blob = blob;
      el.preview.src = URL.createObjectURL(blob);
      el.preview.classList.remove('d-none');
      el.video.classList.add('d-none');
      el.btnReset.classList.remove('d-none');
      recognize();
    }, 'image/jpeg', 0.92);
  }

  function resetCapture() {
    state.blob = null;
    state.captureName = '';
    state.confidence = 0;
    el.preview.classList.add('d-none');
    el.preview.removeAttribute('src');
    el.btnReset.classList.add('d-none');
    if (state.stream) {
      el.video.classList.remove('d-none');
    } else {
      el.placeholder.classList.remove('d-none');
    }
    el.resultPlate.textContent = '—';
    el.resultConfidence.textContent = '—';
    el.resultElapsed.textContent = '—';
    el.resultMessage.textContent = '抓拍后自动识别车牌，识别结果会显示在这里。';
    el.resultImage.classList.add('d-none');
    el.feeBox.classList.add('d-none');
    el.summaryBox.classList.add('d-none');
    el.plateInput.value = '';
    el.plateHint.textContent = '';
  }

  function recognize() {
    if (!state.blob) return;
    setBusy(true, '识别中…');
    const form = new FormData();
    form.append('image', state.blob, 'capture.jpg');
    if (el.entryTime && el.entryTime.value) form.append('entry_time', el.entryTime.value);
    SP.post(state.config.api, form)
      .then(handleResponse)
      .catch(function (err) { SP.toast(err.message, 'error'); })
      .finally(function () { setBusy(false); });
  }

  function confirmManual() {
    const plate = el.plateInput.value.trim().toUpperCase();
    if (!plate) {
      el.plateInput.classList.add('is-invalid');
      el.plateHint.textContent = '请先输入车牌号';
      el.plateHint.className = 'form-text text-danger';
      return;
    }
    setBusy(true, '提交中…');
    const form = new FormData();
    form.append('plate', plate);
    form.append('mode', 'manual');
    form.append('confirm', '1');
    if (state.captureName) form.append('capture_name', state.captureName);
    if (state.confidence) form.append('confidence', state.confidence);
    if (el.entryTime && el.entryTime.value) form.append('entry_time', el.entryTime.value);
    SP.post(state.config.api, form)
      .then(handleResponse)
      .catch(function (err) { SP.toast(err.message, 'error'); })
      .finally(function () { setBusy(false); });
  }

  function handleResponse(res) {
    const data = (res && res.data) || {};
    el.resultPlate.textContent = data.plate || '—';
    el.resultConfidence.textContent = data.confidence_percent !== undefined
      ? data.confidence_percent + '%' : '—';
    el.resultElapsed.textContent = data.elapsed_ms !== undefined ? data.elapsed_ms + ' ms' : '—';
    el.plateHint.textContent = '';
    el.plateHint.className = 'form-text';

    if (data.capture_name) state.captureName = data.capture_name;
    if (data.confidence) state.confidence = data.confidence;
    if (data.plate && !el.plateInput.value) el.plateInput.value = data.plate;

    if (data.image_url) {
      el.resultImage.src = data.image_url;
      el.resultImage.classList.remove('d-none');
    } else if (state.blob) {
      el.resultImage.src = URL.createObjectURL(state.blob);
      el.resultImage.classList.remove('d-none');
    }

    if (data.available !== undefined && el.availableBadge) {
      el.availableBadge.textContent = '剩余车位 ' + data.available;
    }

    if (res.status) {
      el.plateInput.classList.remove('is-invalid');
      el.plateInput.classList.add('is-valid');
      el.resultMessage.textContent = res.message || '业务处理完成。';
      el.resultMessage.className = 'mt-2 small text-success';
      renderSuccess(data, res.message);
      SP.toast(res.message || '处理成功');
      return;
    }

    el.resultMessage.textContent = res.error || '处理失败';
    el.resultMessage.className = 'mt-2 small text-danger';
    SP.toast(res.error || '处理失败', res.errors && res.errors.plate ? 'warn' : 'error');
    if (res.errors && res.errors.plate) {
      el.plateInput.classList.add('is-invalid');
      el.plateHint.textContent = res.errors.plate[0];
      el.plateHint.className = 'form-text text-danger';
    }
    if (data.needs_confirm) {
      el.plateHint.textContent = '识别置信度偏低，请核对车牌后点击“人工确认提交”。';
      el.plateHint.className = 'form-text text-warning';
      el.plateInput.focus();
    }
    if (data.need_entry_time) {
      if (el.entryTime) {
        el.entryTime.classList.add('is-invalid');
        el.entryTime.focus();
        el.plateHint.textContent = '未找到入场记录，请补录入场时间后再次提交。';
        el.plateHint.className = 'form-text text-danger';
      }
    }
  }

  function renderSuccess(data, message) {
    if (state.config.mode === 'entry') {
      const record = data.record;
      if (record) {
        el.summaryBox.classList.remove('d-none');
        el.summaryBox.innerHTML =
          '<div class="d-flex justify-content-between"><span class="text-muted-sm">车牌</span>' +
          '<strong class="plate">' + SP.escape(record.plate) + '</strong></div>' +
          '<div class="d-flex justify-content-between mt-1"><span class="text-muted-sm">入场时间</span>' +
          '<span>' + SP.escape(record.entry_time) + '</span></div>' +
          '<div class="d-flex justify-content-between mt-1"><span class="text-muted-sm">记录来源</span>' +
          '<span>' + SP.escape(record.source_label) + '</span></div>' +
          (data.vehicle ? '<div class="alert alert-success py-2 px-3 mt-2 mb-0 small">车主：' +
            SP.escape(data.vehicle.owner) + '（' + SP.escape(data.vehicle.type) + '）' +
            (data.vehicle.is_monthly ? '，月卡有效至 ' + SP.escape(data.vehicle.monthly_until) : '，未办理月卡') +
            '</div>' : '<div class="alert alert-warning py-2 px-3 mt-2 mb-0 small">该车牌尚未建档，建议在车辆档案中补充信息。</div>');

        const list = document.getElementById('parkedList');
        if (list && record.status === 'parked') {
          const empty = document.getElementById('parkedEmpty');
          if (empty) empty.remove();
          const tr = document.createElement('tr');
          tr.innerHTML = '<td class="plate">' + SP.escape(record.plate) + '</td>' +
            '<td>' + SP.escape(record.entry_time.slice(11)) + '</td>' +
            '<td><span class="tag tag-parked">在场</span></td>';
          list.prepend(tr);
          while (list.children.length > 8) list.lastElementChild.remove();
        }
      }
    } else {
      el.feeBox.classList.remove('d-none');
      const amount = data.amount !== null && data.amount !== undefined ? Number(data.amount) : 0;
      document.getElementById('feeAmount').textContent = '¥ ' + amount.toFixed(2);
      document.getElementById('feeDuration').textContent = data.record ? data.record.duration_label : '—';
      document.getElementById('feeStatus').textContent = data.status_label || (data.record ? data.record.status_label : '—');
      document.getElementById('feeDetail').textContent = data.billing_detail || '';
      const feeAmount = document.getElementById('feeAmount');
      feeAmount.className = amount > 0 ? 'fee-amount text-danger' : 'fee-amount text-success';
      if (data.record) {
        const list = document.getElementById('exitList');
        if (list) {
          const empty = document.getElementById('exitEmpty');
          if (empty) empty.remove();
          const tr = document.createElement('tr');
          tr.innerHTML = '<td class="plate">' + SP.escape(data.record.plate) + '</td>' +
            '<td>' + SP.escape(data.record.exit_time.slice(11)) + '</td>' +
            '<td class="text-end">' + Number(data.record.amount).toFixed(2) + '</td>' +
            '<td>' + SP.statusTag(data.record.status, data.record.status_label) + '</td>';
          list.prepend(tr);
          while (list.children.length > 8) list.lastElementChild.remove();
        }
      }
    }
    el.plateInput.classList.add('is-valid');
  }

  window.initGate = function (config) {
    state.config = config;
    cache();

    el.btnCamera && el.btnCamera.addEventListener('click', startCamera);
    el.btnCapture && el.btnCapture.addEventListener('click', captureFrame);
    el.btnReset && el.btnReset.addEventListener('click', resetCapture);
    el.btnConfirm && el.btnConfirm.addEventListener('click', confirmManual);
    el.btnUpload && el.btnUpload.addEventListener('click', function () { el.fileInput.click(); });

    el.fileInput && el.fileInput.addEventListener('change', function () {
      const file = el.fileInput.files && el.fileInput.files[0];
      if (!file) return;
      state.blob = file;
      el.preview.src = URL.createObjectURL(file);
      el.preview.classList.remove('d-none');
      el.video.classList.add('d-none');
      el.btnReset.classList.remove('d-none');
      recognize();
      el.fileInput.value = '';
    });

    el.plateInput && el.plateInput.addEventListener('keydown', function (event) {
      if (event.key === 'Enter') {
        event.preventDefault();
        confirmManual();
      }
    });
    SP.bindPlateValidation(el.plateInput);
    resetCapture();
    if (config.autoCamera) startCamera();
  };
})();
