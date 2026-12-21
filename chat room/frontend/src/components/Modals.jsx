import React, { useState } from 'react';
import { X, Copy, Check, Pin, FileText, Plus, Trash2 } from 'lucide-react';
import { resolveApiUrl, getShareTargetUrl } from '../utils/api';

export function QRModal({ shareUrl, lanUrl, publicUrl, onClose }) {
  const [copied, setCopied] = useState(false);
  const [live, setLive] = useState({
    share_url: shareUrl,
    lan_url: lanUrl,
    public_url: publicUrl,
    localhost_url: '',
    tunnel_status: publicUrl ? 'verified' : 'offline',
    online_count: null,
  });

  React.useEffect(() => {
    let active = true;
    const load = () => {
      fetch(resolveApiUrl('/api/connection-status'))
        .then((r) => (r.ok ? r.json() : null))
        .then((d) => {
          if (active && d) setLive(d);
        })
        .catch(() => {});
    };
    load();
    const t = setInterval(load, 3000);
    return () => {
      active = false;
      clearInterval(t);
    };
  }, []);

  const activeShare = getShareTargetUrl(live.share_url || shareUrl);

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(activeShare);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      window.prompt('Copy URL:', activeShare);
    }
  };

  return (
    <div className="modal-overlay" onClick={onClose}>
      <div className="modal-card" onClick={(e) => e.stopPropagation()}>
        <div className="modal-header">
          <h3>Share Group Chat</h3>
          <button type="button" className="icon-btn" onClick={onClose}>
            <X size={18} />
          </button>
        </div>
        <div className="modal-body qr-modal-body">
          <p className="modal-hint">
            Scan this QR code with a phone camera or share the link below. Users open the name-entry page directly.
          </p>
          <div className="qr-image-wrap">
            <img
              src={resolveApiUrl(`/api/qr?url=${encodeURIComponent(activeShare)}`)}
              alt="Group Chat Join QR Code"
              className="qr-image"
            />
          </div>
          <div className="url-copy-box">
            <input type="text" readOnly value={activeShare} />
            <button type="button" className="btn-primary small" onClick={handleCopy}>
              {copied ? <Check size={15} /> : <Copy size={15} />}
              {copied ? 'Copied' : 'Copy'}
            </button>
          </div>
          <div className="url-details">
            <div>
              <strong>Tunnel Status:</strong>{' '}
              {live.tunnel_status === 'verified'
                ? 'Connected & Verified (Public HTTPS)'
                : live.tunnel_status === 'starting'
                ? 'Starting...'
                : 'Offline (LAN / Localhost only)'}
            </div>
            {live.localhost_url && <div><strong>Localhost:</strong> {live.localhost_url}</div>}
            {live.lan_url && <div><strong>LAN Wi-Fi:</strong> {live.lan_url}</div>}
            {live.public_url && <div><strong>Public HTTPS:</strong> {live.public_url}</div>}
          </div>
        </div>
      </div>
    </div>
  );
}

export function GroupInfoModal({ room, onlineUsers, messages, onClose }) {
  const pinned = messages.filter((m) => m.is_pinned && !m.is_deleted);
  const files = messages.filter((m) => (m.msg_type === 'image' || m.msg_type === 'file') && !m.is_deleted);

  return (
    <div className="modal-overlay" onClick={onClose}>
      <div className="modal-card" onClick={(e) => e.stopPropagation()}>
        <div className="modal-header">
          <h3>Group Information</h3>
          <button type="button" className="icon-btn" onClick={onClose}>
            <X size={18} />
          </button>
        </div>
        <div className="modal-body info-modal-body">
          <div className="info-section">
            <h4>{room?.name}</h4>
            <p>{room?.description}</p>
            <div className="info-stats">
              <span>{onlineUsers.length} active connections</span>
              <span>{pinned.length} pinned</span>
              <span>{files.length} shared files</span>
            </div>
          </div>

          <div className="info-section">
            <h5><Pin size={14} /> Pinned Messages ({pinned.length})</h5>
            {pinned.length === 0 ? (
              <p className="muted-text">No pinned messages yet.</p>
            ) : (
              <div className="info-list">
                {pinned.map((m) => (
                  <div key={m.id} className="info-list-item">
                    <strong>{m.sender_name}:</strong> {m.content || m.file_name}
                  </div>
                ))}
              </div>
            )}
          </div>

          <div className="info-section">
            <h5><FileText size={14} /> Shared Media & Files ({files.length})</h5>
            {files.length === 0 ? (
              <p className="muted-text">No files shared yet.</p>
            ) : (
              <div className="info-list">
                {files.slice(-10).reverse().map((m) => (
                  <a
                    key={m.id}
                    href={m.file_url}
                    target="_blank"
                    rel="noreferrer"
                    className="info-list-item link"
                  >
                    {m.file_name} — <span className="muted-text">{m.sender_name}</span>
                  </a>
                ))}
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}

export function PollModal({ onCreate, onClose }) {
  const [question, setQuestion] = useState('');
  const [options, setOptions] = useState(['', '']);
  const [allowMultiple, setAllowMultiple] = useState(false);

  const handleOptionChange = (idx, val) => {
    const next = [...options];
    next[idx] = val;
    setOptions(next);
  };

  const addOption = () => {
    if (options.length < 8) setOptions([...options, '']);
  };

  const removeOption = (idx) => {
    if (options.length > 2) {
      setOptions(options.filter((_, i) => i !== idx));
    }
  };

  const handleSubmit = (e) => {
    e.preventDefault();
    const q = question.trim();
    const cleanOpts = options.map((o) => o.trim()).filter(Boolean);
    if (!q || cleanOpts.length < 2) return;
    onCreate({ question: q, options: cleanOpts, allowMultiple });
    onClose();
  };

  return (
    <div className="modal-overlay" onClick={onClose}>
      <div className="modal-card" onClick={(e) => e.stopPropagation()}>
        <div className="modal-header">
          <h3>Create Group Poll</h3>
          <button type="button" className="icon-btn" onClick={onClose}>
            <X size={18} />
          </button>
        </div>
        <form onSubmit={handleSubmit} className="modal-body poll-form">
          <label>Question</label>
          <input
            type="text"
            placeholder="Ask the group a question..."
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            maxLength={300}
            required
            autoFocus
          />

          <label>Options</label>
          <div className="poll-options-inputs">
            {options.map((opt, idx) => (
              <div key={idx} className="poll-opt-row">
                <input
                  type="text"
                  placeholder={`Option ${idx + 1}`}
                  value={opt}
                  onChange={(e) => handleOptionChange(idx, e.target.value)}
                  maxLength={120}
                  required={idx < 2}
                />
                {options.length > 2 && (
                  <button
                    type="button"
                    className="icon-btn"
                    onClick={() => removeOption(idx)}
                  >
                    <Trash2 size={15} />
                  </button>
                )}
              </div>
            ))}
          </div>

          {options.length < 8 && (
            <button type="button" className="link-btn" onClick={addOption}>
              <Plus size={14} /> Add Option
            </button>
          )}

          <label className="checkbox-row">
            <input
              type="checkbox"
              checked={allowMultiple}
              onChange={(e) => setAllowMultiple(e.target.checked)}
            />
            <span>Allow multiple choices</span>
          </label>

          <div className="modal-actions">
            <button type="button" className="btn-secondary" onClick={onClose}>
              Cancel
            </button>
            <button type="submit" className="btn-primary">
              Send Poll
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
