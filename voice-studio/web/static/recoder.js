/* Voice Studio - rekam mic jadi PCM 16kHz mono (WAV lossless) agar seakurat terminal */
(function () {
    var btnStart = document.getElementById("btnStart");
    var btnStop = document.getElementById("btnStop");
    var txt = document.getElementById("result");
    var status = document.getElementById("status");
    var btnSave = document.getElementById("btnSaveNote");
    var btnDown = document.getElementById("btnDownload");
    if (!btnStart) return;

    var TARGET_RATE = 16000;
    var audioCtx = null, sourceNode = null, processor = null, gainNode = null;
    var stream = null, chunks = [], busy = false, isRecording = false;

    function setStatus(m) { status.textContent = m; }

    btnStart.addEventListener("click", start);
    btnStop.addEventListener("click", stop);

    async function start() {
        if (busy || isRecording) return;
        try { stream = await navigator.mediaDevices.getUserMedia({ audio: true }); }
        catch (err) { setStatus("Microphone not allowed: " + err.message); return; }

        audioCtx = new (window.AudioContext || window.webkitAudioContext)();
        sourceNode = audioCtx.createMediaStreamSource(stream);
        processor = audioCtx.createScriptProcessor(4096, 1, 1);
        gainNode = audioCtx.createGain();
        gainNode.gain.value = 0;
        var ctxRate = audioCtx.sampleRate;
        chunks = [];

        processor.onaudioprocess = function (e) {
            var ch = e.inputBuffer.getChannelData(0);
            if (ctxRate === TARGET_RATE) {
                var copy = new Float32Array(ch.length); copy.set(ch); chunks.push(copy);
            } else {
                var ratio = ctxRate / TARGET_RATE;
                var len = Math.floor(ch.length / ratio);
                if (len <= 0) return;
                var out = new Float32Array(len);
                for (var i = 0; i < len; i++) out[i] = ch[Math.floor(i * ratio)];
                chunks.push(out);
            }
        };

        sourceNode.connect(processor);
        processor.connect(gainNode);
        gainNode.connect(audioCtx.destination);
        isRecording = true;
        btnStart.disabled = true;
        btnStop.disabled = false;
        setStatus("Recording 16kHz mono... speak then click Stop.");
    }

    function stop() {
        if (!isRecording) return;
        isRecording = false;
        try { sourceNode.disconnect(); } catch (e) {}
        try { processor.disconnect(); } catch (e) {}
        try { gainNode.disconnect(); } catch (e) {}
        if (audioCtx && audioCtx.state !== "closed") { audioCtx.close().catch(function(){}); }
        if (stream) { stream.getTracks().forEach(function (t) { t.stop(); }); }
        btnStart.disabled = false;
        btnStop.disabled = true;

        var total = 0, idx = 0, k;
        for (k = 0; k < chunks.length; k++) total += chunks[k].length;
        var pcm = new Float32Array(total);
        for (k = 0; k < chunks.length; k++) { pcm.set(chunks[k], idx); idx += chunks[k].length; }
        chunks = [];

        if (idx < TARGET_RATE) { setStatus("Recording too short / no speech."); return; }

        setStatus("Sending to server & transcribing...");
        var wav = encodeWav(trimSilence(pcm), TARGET_RATE);
        sendToServer(wav);
    }

    function trimSilence(pcm, threshold) {
        threshold = threshold || 0.01;
        var start = 0, end;
        while (start < pcm.length && Math.abs(pcm[start]) < threshold) start++;
        end = pcm.length - 1;
        while (end > start && Math.abs(pcm[end]) < threshold) end--;
        start = Math.max(0, start - Math.floor(TARGET_RATE * 0.25));
        end = Math.min(pcm.length - 1, end + Math.floor(TARGET_RATE * 0.4));
        return pcm.slice(start, end + 1);
    }

    function encodeWav(pcm, sampleRate) {
        var n = pcm.length;
        var buffer = new ArrayBuffer(44 + n * 2);
        var view = new DataView(buffer);
        function writeStr(o, s) { for (var i = 0; i < s.length; i++) view.setUint8(o + i, s.charCodeAt(i)); }
        writeStr(0, "RIFF"); view.setUint32(4, 36 + n * 2, true); writeStr(8, "WAVE");
        writeStr(12, "fmt "); view.setUint32(16, 16, true);
        view.setUint16(20, 1, true); view.setUint16(22, 1, true);
        view.setUint32(24, sampleRate, true); view.setUint32(28, sampleRate * 2, true);
        view.setUint16(32, 2, true); view.setUint16(34, 16, true);
        writeStr(36, "data"); view.setUint32(40, n * 2, true);
        for (var i = 0; i < n; i++) {
            var s = pcm[i]; s = Math.max(-1, Math.min(1, s));
            view.setInt16(44 + i * 2, s < 0 ? s * 32768 : s * 32767, true);
        }
        return new Blob([buffer], { type: "audio/wav" });
    }

    async function sendToServer(blob) {
        busy = true;
        var fd = new FormData();
        fd.append("audio", blob, "rekaman.wav");
        try {
            var res = await fetch("/api/stt", { method: "POST", body: fd });
            var data = await res.json();
            if (data.text) { txt.value = data.text; btnSave.disabled = false;
                setStatus("OK. Save as note if needed."); }
            else { txt.value = ""; setStatus("No text detected: " + (data.error || "")); }
        } catch (err) { setStatus("Error: " + err.message); }
        finally { busy = false; }
    }

    btnSave.addEventListener("click", async function () {
        if (!txt.value.trim()) return;
        var res = await fetch("/api/catatan", { method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ judul: txt.value.slice(0, 80), isi: txt.value, tag: "suara" }) });
        var data = await res.json();
        btnSave.disabled = true;
        setStatus(data.ok ? "Note saved." : "Failed to save note.");
    });

    btnDown.addEventListener("click", function () {
        if (!txt.value.trim()) return;
        var blob = new Blob([txt.value + "\n"], { type: "text/plain;charset=utf-8" });
        var a = document.createElement("a");
        a.href = URL.createObjectURL(blob);
        a.download = "transkrip_" + Date.now() + ".txt";
        a.click();
        URL.revokeObjectURL(a.href);
    });
})();
