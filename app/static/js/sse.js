function streamJob(jobId, onUpdate, onComplete) {
  let closed = false;
  let pollTimer = null;
  let backoffMs = 1000;
  const maxBackoffMs = 16000;
  let source = null;

  function clearPoll() {
    if (pollTimer) {
      clearTimeout(pollTimer);
      pollTimer = null;
    }
  }

  function terminal(data) {
    return data && (data.status === "completed" || data.status === "failed");
  }

  function finish(data) {
    if (closed) return;
    closed = true;
    clearPoll();
    if (source) {
      source.close();
      source = null;
    }
    onComplete(data);
  }

  function schedulePoll() {
    clearPoll();
    pollTimer = setTimeout(pollJob, backoffMs);
  }

  function pollJob() {
    if (closed) return;
    fetch(`/api/jobs/${jobId}`)
      .then((response) => {
        if (!response.ok) throw new Error("poll failed");
        return response.json();
      })
      .then((data) => {
        if (closed) return;
        onUpdate(data);
        if (terminal(data)) {
          finish(data);
        } else {
          backoffMs = Math.min(backoffMs * 2, maxBackoffMs);
          schedulePoll();
        }
      })
      .catch(() => {
        if (closed) return;
        backoffMs = Math.min(backoffMs * 2, maxBackoffMs);
        schedulePoll();
      });
  }

  source = new EventSource(`/api/jobs/${jobId}/stream`);
  source.onmessage = (event) => {
    if (closed || !event.data) return;
    let data;
    try {
      data = JSON.parse(event.data);
    } catch {
      return;
    }
    if (!data || typeof data !== "object") return;
    onUpdate(data);
    if (terminal(data)) {
      finish(data);
    }
  };
  source.onerror = () => {
    if (closed) return;
    if (source) {
      source.close();
      source = null;
    }
    backoffMs = 1000;
    schedulePoll();
  };

  return {
    close() {
      closed = true;
      clearPoll();
      if (source) {
        source.close();
        source = null;
      }
    },
  };
}

window.streamJob = streamJob;
