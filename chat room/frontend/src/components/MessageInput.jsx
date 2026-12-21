import React, { useRef, useState } from 'react';
import {
  Send,
  Smile,
  Image as ImageIcon,
  Paperclip,
  BarChart2,
  X,
} from 'lucide-react';

const EMOJI_LIST = [
  '😀', '😂', '😊', '😍', '🤔', '😎', '🙌', '👍',
  '👏', '🎉', '❤️', '🔥', '✅', '⚡', '🚀', '🙏',
  '😮', '😢', '😅', '🤝', '💡', '📌', '📊', '🌐',
];

export default function MessageInput({
  onSendMessage,
  onUploadFile,
  onTyping,
  onOpenPoll,
  replyTo,
  onCancelReply,
  disabled,
}) {
  const [text, setText] = useState('');
  const [showEmoji, setShowEmoji] = useState(false);
  const [uploadProgress, setUploadProgress] = useState(null);
  const [uploadError, setUploadError] = useState('');

  const imageInputRef = useRef(null);
  const fileInputRef = useRef(null);
  const typingTimeoutRef = useRef(null);

  const handleTextChange = (e) => {
    const val = e.target.value;
    setText(val);
    onTyping(true);
    if (typingTimeoutRef.current) clearTimeout(typingTimeoutRef.current);
    typingTimeoutRef.current = setTimeout(() => {
      onTyping(false);
    }, 2500);
  };

  const handleSend = () => {
    const trimmed = text.trim();
    if (!trimmed || disabled) return;
    onSendMessage(trimmed, replyTo?.id || null);
    setText('');
    setShowEmoji(false);
    onTyping(false);
    if (replyTo) onCancelReply();
  };

  const handleKeyDown = (e) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      handleSend();
    }
  };

  const handleFileSelected = async (e) => {
    const file = e.target.files?.[0];
    e.target.value = '';
    if (!file) return;

    setUploadError('');
    setUploadProgress(0);
    try {
      await onUploadFile({
        file,
        caption: text.trim(),
        replyToId: replyTo?.id || '',
        onProgress: (pct) => setUploadProgress(pct),
      });
      setText('');
      if (replyTo) onCancelReply();
    } catch (err) {
      setUploadError(err.message || 'Upload failed');
      setTimeout(() => setUploadError(''), 4000);
    } finally {
      setUploadProgress(null);
    }
  };

  return (
    <div className="message-input-container">
      {replyTo && (
        <div className="reply-banner">
          <div className="reply-banner-content">
            <strong>Replying to {replyTo.sender_name}</strong>
            <span>{replyTo.content || replyTo.file_name || 'Attachment'}</span>
          </div>
          <button type="button" className="icon-btn" onClick={onCancelReply}>
            <X size={16} />
          </button>
        </div>
      )}

      {uploadProgress !== null && (
        <div className="upload-progress-bar">
          <div className="upload-progress-fill" style={{ width: `${uploadProgress}%` }} />
          <span>Uploading... {uploadProgress}%</span>
        </div>
      )}

      {uploadError && <div className="upload-error-banner">{uploadError}</div>}

      {showEmoji && (
        <div className="emoji-picker-popover">
          {EMOJI_LIST.map((em) => (
            <button
              key={em}
              type="button"
              onClick={() => setText((prev) => prev + em)}
            >
              {em}
            </button>
          ))}
        </div>
      )}

      <div className="message-input-row">
        <div className="input-tools">
          <button
            type="button"
            className="tool-btn"
            title="Emoji"
            onClick={() => setShowEmoji((v) => !v)}
            disabled={disabled}
          >
            <Smile size={19} />
          </button>
          <button
            type="button"
            className="tool-btn"
            title="Share Image"
            onClick={() => imageInputRef.current?.click()}
            disabled={disabled}
          >
            <ImageIcon size={19} />
          </button>
          <button
            type="button"
            className="tool-btn"
            title="Share File"
            onClick={() => fileInputRef.current?.click()}
            disabled={disabled}
          >
            <Paperclip size={19} />
          </button>
          <button
            type="button"
            className="tool-btn"
            title="Create Poll"
            onClick={onOpenPoll}
            disabled={disabled}
          >
            <BarChart2 size={19} />
          </button>
        </div>

        <textarea
          rows={1}
          placeholder="Type a message (Enter to send, Shift+Enter for new line)..."
          value={text}
          onChange={handleTextChange}
          onKeyDown={handleKeyDown}
          disabled={disabled}
          maxLength={2000}
        />

        <button
          type="button"
          className="send-btn"
          onClick={handleSend}
          disabled={disabled || !text.trim()}
          title="Send Message"
        >
          <Send size={18} />
        </button>

        <input
          ref={imageInputRef}
          type="file"
          accept="image/png,image/jpeg,image/gif,image/webp"
          style={{ display: 'none' }}
          onChange={handleFileSelected}
        />
        <input
          ref={fileInputRef}
          type="file"
          style={{ display: 'none' }}
          onChange={handleFileSelected}
        />
      </div>
    </div>
  );
}
