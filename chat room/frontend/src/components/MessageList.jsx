import React, { useEffect, useRef, useState } from 'react';
import {
  Reply,
  Smile,
  Pin,
  Pencil,
  Trash2,
  Download,
  FileText,
  ArrowDown,
  Megaphone,
  Check,
  X,
} from 'lucide-react';
import { getAvatarColor, getInitials } from '../utils/avatar';
import { resolveApiUrl } from '../utils/api';

const QUICK_REACTIONS = ['👍', '❤️', '😂', '😮', '🎉', '🙏'];

function formatTime(ts) {
  const d = new Date(ts * 1000);
  return d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
}

function formatDateLabel(ts) {
  const d = new Date(ts * 1000);
  const today = new Date();
  const yesterday = new Date();
  yesterday.setDate(today.getDate() - 1);

  if (d.toDateString() === today.toDateString()) return 'Today';
  if (d.toDateString() === yesterday.toDateString()) return 'Yesterday';
  return d.toLocaleDateString([], { month: 'short', day: 'numeric', year: 'numeric' });
}

function formatBytes(bytes) {
  if (!bytes) return '';
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export default function MessageList({
  messages,
  currentUserId,
  typingUsers,
  onReply,
  onReact,
  onPin,
  onEdit,
  onDelete,
  onVotePoll,
}) {
  const containerRef = useRef(null);
  const bottomRef = useRef(null);
  const [atBottom, setAtBottom] = useState(true);
  const [unreadCount, setUnreadCount] = useState(0);
  const [pickerMsgId, setPickerMsgId] = useState(null);
  const [editingId, setEditingId] = useState(null);
  const [editText, setEditText] = useState('');
  const [lightboxUrl, setLightboxUrl] = useState(null);
  const prevLenRef = useRef(messages.length);

  const handleScroll = () => {
    const el = containerRef.current;
    if (!el) return;
    const distance = el.scrollHeight - el.scrollTop - el.clientHeight;
    const nearBottom = distance < 80;
    setAtBottom(nearBottom);
    if (nearBottom) setUnreadCount(0);
  };

  useEffect(() => {
    const newCount = messages.length - prevLenRef.current;
    prevLenRef.current = messages.length;
    if (atBottom) {
      bottomRef.current?.scrollIntoView({ behavior: 'smooth' });
      setUnreadCount(0);
    } else if (newCount > 0) {
      setUnreadCount((c) => c + newCount);
    }
  }, [messages.length, atBottom]);

  const scrollToBottom = () => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' });
    setUnreadCount(0);
    setAtBottom(true);
  };

  const startEdit = (msg) => {
    setEditingId(msg.id);
    setEditText(msg.content);
  };

  const submitEdit = (msgId) => {
    if (editText.trim()) {
      onEdit(msgId, editText.trim());
    }
    setEditingId(null);
    setEditText('');
  };

  const activeTypers = typingUsers.filter((t) => t.user_id !== currentUserId);
  let lastDateStr = '';

  return (
    <div className="message-list-wrap">
      <div className="message-list" ref={containerRef} onScroll={handleScroll}>
        {messages.map((msg) => {
          const dateLabel = formatDateLabel(msg.created_at);
          const showDateSep = dateLabel !== lastDateStr;
          lastDateStr = dateLabel;

          if (msg.msg_type === 'system') {
            return (
              <React.Fragment key={msg.id}>
                {showDateSep && (
                  <div className="date-separator">
                    <span>{dateLabel}</span>
                  </div>
                )}
                <div className="system-notice">
                  <span>{msg.content}</span>
                </div>
              </React.Fragment>
            );
          }

          if (msg.msg_type === 'announcement') {
            return (
              <React.Fragment key={msg.id}>
                {showDateSep && (
                  <div className="date-separator">
                    <span>{dateLabel}</span>
                  </div>
                )}
                <div className="announcement-banner">
                  <Megaphone size={16} />
                  <div>
                    <strong>Announcement:</strong> {msg.content}
                  </div>
                </div>
              </React.Fragment>
            );
          }

          const isOwn = msg.user_id === currentUserId;
          const avatarBg = getAvatarColor(msg.sender_name, msg.sender_avatar);
          const reactionEntries = Object.entries(msg.reactions || {}).filter(
            ([, users]) => users && users.length > 0
          );

          return (
            <React.Fragment key={msg.id}>
              {showDateSep && (
                <div className="date-separator">
                  <span>{dateLabel}</span>
                </div>
              )}

              <div className={`msg-row ${isOwn ? 'own' : 'other'}`}>
                {!isOwn && (
                  <div className="msg-avatar" style={{ backgroundColor: avatarBg }}>
                    {getInitials(msg.sender_name)}
                  </div>
                )}

                <div className={`msg-bubble ${isOwn ? 'own' : 'other'} ${msg.is_deleted ? 'deleted' : ''}`}>
                  <div className="msg-header-row">
                    {!isOwn && (
                      <span className="msg-sender" style={{ color: avatarBg }}>
                        {msg.sender_name}
                      </span>
                    )}
                    {msg.is_pinned && (
                      <span className="pinned-tag" title="Pinned message">
                        <Pin size={11} /> Pinned
                      </span>
                    )}
                  </div>

                  {msg.reply_preview && !msg.is_deleted && (
                    <div className="reply-quote">
                      <div className="reply-quote-sender">{msg.reply_preview.sender_name}</div>
                      <div className="reply-quote-text">{msg.reply_preview.content}</div>
                    </div>
                  )}

                  {!msg.is_deleted && msg.msg_type === 'image' && msg.file_url && (
                    <div className="msg-image-wrap">
                      <img
                        src={resolveApiUrl(msg.file_url)}
                        alt={msg.file_name || 'Shared image'}
                        className="msg-image"
                        onClick={() => setLightboxUrl(resolveApiUrl(msg.file_url))}
                      />
                    </div>
                  )}

                  {!msg.is_deleted && msg.msg_type === 'file' && msg.file_url && (
                    <a
                      href={resolveApiUrl(msg.file_url)}
                      download={msg.file_name}
                      className="msg-file-card"
                      target="_blank"
                      rel="noreferrer"
                    >
                      <FileText size={22} />
                      <div className="file-meta">
                        <div className="file-name">{msg.file_name}</div>
                        <div className="file-size">{formatBytes(msg.file_size)}</div>
                      </div>
                      <Download size={16} />
                    </a>
                  )}

                  {!msg.is_deleted && msg.msg_type === 'poll' && msg.poll && (
                    <div className="poll-card">
                      <div className="poll-question">{msg.poll.question}</div>
                      <div className="poll-hint">
                        {msg.poll.allow_multiple ? 'Multiple choices allowed' : 'Select one option'}
                      </div>
                      <div className="poll-options">
                        {(() => {
                          const totalVotes = msg.poll.options.reduce(
                            (acc, o) => acc + o.votes.length,
                            0
                          );
                          return msg.poll.options.map((opt) => {
                            const voted = opt.votes.includes(currentUserId);
                            const pct =
                              totalVotes > 0
                                ? Math.round((opt.votes.length / totalVotes) * 100)
                                : 0;
                            return (
                              <button
                                key={opt.index}
                                type="button"
                                className={`poll-option-btn ${voted ? 'voted' : ''}`}
                                onClick={() => onVotePoll(msg.poll.id, opt.index)}
                              >
                                <div className="poll-bar" style={{ width: `${pct}%` }} />
                                <span className="poll-opt-text">
                                  {voted && <Check size={13} />} {opt.text}
                                </span>
                                <span className="poll-opt-count">
                                  {opt.votes.length} ({pct}%)
                                </span>
                              </button>
                            );
                          });
                        })()}
                      </div>
                    </div>
                  )}

                  {editingId === msg.id ? (
                    <div className="edit-inline">
                      <input
                        type="text"
                        value={editText}
                        onChange={(e) => setEditText(e.target.value)}
                        onKeyDown={(e) => {
                          if (e.key === 'Enter') submitEdit(msg.id);
                          if (e.key === 'Escape') setEditingId(null);
                        }}
                        autoFocus
                      />
                      <button type="button" className="icon-btn" onClick={() => submitEdit(msg.id)}>
                        <Check size={14} />
                      </button>
                      <button type="button" className="icon-btn" onClick={() => setEditingId(null)}>
                        <X size={14} />
                      </button>
                    </div>
                  ) : (
                    msg.content &&
                    msg.msg_type !== 'poll' && (
                      <div className="msg-text">{msg.content}</div>
                    )
                  )}

                  <div className="msg-footer-row">
                    {msg.is_edited && !msg.is_deleted && (
                      <span className="edited-tag">edited</span>
                    )}
                    <span className="msg-time">{formatTime(msg.created_at)}</span>
                  </div>

                  {!msg.is_deleted && reactionEntries.length > 0 && (
                    <div className="reactions-bar">
                      {reactionEntries.map(([emoji, users]) => {
                        const mine = users.includes(currentUserId);
                        return (
                          <button
                            key={emoji}
                            type="button"
                            className={`reaction-chip ${mine ? 'mine' : ''}`}
                            onClick={() => onReact(msg.id, emoji)}
                          >
                            <span>{emoji}</span>
                            <span>{users.length}</span>
                          </button>
                        );
                      })}
                    </div>
                  )}

                  {!msg.is_deleted && (
                    <div className={`msg-actions ${isOwn ? 'own' : 'other'}`}>
                      <button
                        type="button"
                        title="Reply"
                        onClick={() => onReply(msg)}
                      >
                        <Reply size={14} />
                      </button>
                      <button
                        type="button"
                        title="React"
                        onClick={() =>
                          setPickerMsgId(pickerMsgId === msg.id ? null : msg.id)
                        }
                      >
                        <Smile size={14} />
                      </button>
                      <button
                        type="button"
                        title={msg.is_pinned ? 'Unpin' : 'Pin'}
                        onClick={() => onPin(msg.id)}
                      >
                        <Pin size={14} />
                      </button>
                      {isOwn && msg.msg_type === 'text' && (
                        <button
                          type="button"
                          title="Edit"
                          onClick={() => startEdit(msg)}
                        >
                          <Pencil size={14} />
                        </button>
                      )}
                      {isOwn && (
                        <button
                          type="button"
                          title="Delete"
                          onClick={() => onDelete(msg.id)}
                        >
                          <Trash2 size={14} />
                        </button>
                      )}
                    </div>
                  )}

                  {pickerMsgId === msg.id && (
                    <div className={`quick-reaction-popover ${isOwn ? 'own' : 'other'}`}>
                      {QUICK_REACTIONS.map((em) => (
                        <button
                          key={em}
                          type="button"
                          onClick={() => {
                            onReact(msg.id, em);
                            setPickerMsgId(null);
                          }}
                        >
                          {em}
                        </button>
                      ))}
                    </div>
                  )}
                </div>
              </div>
            </React.Fragment>
          );
        })}

        {activeTypers.length > 0 && (
          <div className="typing-indicator">
            <span className="typing-dots">
              <i />
              <i />
              <i />
            </span>
            <span>
              {activeTypers.map((t) => t.display_name).join(', ')}{' '}
              {activeTypers.length === 1 ? 'is' : 'are'} typing...
            </span>
          </div>
        )}

        <div ref={bottomRef} />
      </div>

      {unreadCount > 0 && (
        <button type="button" className="new-messages-pill" onClick={scrollToBottom}>
          <ArrowDown size={14} />
          {unreadCount} new {unreadCount === 1 ? 'message' : 'messages'}
        </button>
      )}

      {lightboxUrl && (
        <div className="lightbox-overlay" onClick={() => setLightboxUrl(null)}>
          <img src={lightboxUrl} alt="Full preview" />
        </div>
      )}
    </div>
  );
}
