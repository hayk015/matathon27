import React, { useEffect, useState } from 'react';
import { MessageSquare, Users, Shield, Lock, ArrowRight, QrCode } from 'lucide-react';
import { AVATAR_COLORS, getInitials } from '../utils/avatar';
import { fetchRoomInfo, joinChatRoom, resolveApiUrl, getShareTargetUrl } from '../utils/api';

export default function JoinScreen({ onJoined, onOpenAdmin }) {
  const [roomInfo, setRoomInfo] = useState(null);
  const [displayName, setDisplayName] = useState('');
  const [selectedColor, setSelectedColor] = useState(AVATAR_COLORS[0]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    let active = true;
    fetchRoomInfo()
      .then((data) => {
        if (active) setRoomInfo(data);
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, []);

  const handleSubmit = async (e) => {
    e.preventDefault();
    const trimmed = displayName.trim();
    if (!trimmed) {
      setError('Please enter your display name.');
      return;
    }
    setError('');
    setLoading(true);
    try {
      const existingId = sessionStorage.getItem('netpulse_user_id');
      const data = await joinChatRoom({
        displayName: trimmed,
        avatar: selectedColor,
        userId: existingId,
      });
      sessionStorage.setItem('netpulse_user_id', data.user.id);
      sessionStorage.setItem('netpulse_user_name', data.user.display_name);
      sessionStorage.setItem('netpulse_user_avatar', data.user.avatar);
      onJoined(data);
    } catch (err) {
      setError(err.message || 'Could not join chat.');
    } finally {
      setLoading(false);
    }
  };

  const appName = roomInfo?.app_name || 'NetPulse Group Chat';
  const roomName = roomInfo?.room?.name || 'Main Network Room';
  const roomDesc =
    roomInfo?.room?.description ||
    'Real-time multi-user group chat across LAN, Wi-Fi, and mobile networks.';
  const onlineCount = roomInfo?.online_count ?? 0;
  const isLocked = roomInfo?.room?.is_locked ?? false;
  const qrTargetUrl = getShareTargetUrl(roomInfo?.share_url);
  const qrImageSrc = resolveApiUrl(`/api/qr?url=${encodeURIComponent(qrTargetUrl)}`);

  return (
    <div className="join-page">
      <div className="join-card">
        <div className="join-header">
          <div className="brand-icon">
            <MessageSquare size={26} />
          </div>
          <div>
            <h1>{appName}</h1>
            <p className="subtitle">{roomName}</p>
          </div>
        </div>

        <p className="join-description">{roomDesc}</p>

        <div className="join-status-bar">
          <span className="status-pill online">
            <Users size={14} />
            {onlineCount} {onlineCount === 1 ? 'user' : 'users'} online
          </span>
          {isLocked && (
            <span className="status-pill locked">
              <Lock size={14} />
              Room Locked
            </span>
          )}
        </div>

        <form onSubmit={handleSubmit} className="join-form">
          <label htmlFor="display-name">Display Name</label>
          <input
            id="display-name"
            type="text"
            placeholder="Enter your name (e.g., Alex)"
            value={displayName}
            onChange={(e) => setDisplayName(e.target.value)}
            maxLength={32}
            autoFocus
            disabled={loading}
          />

          <div className="avatar-picker-section">
            <span className="picker-label">Profile Badge Color (Optional)</span>
            <div className="avatar-picker-row">
              <div
                className="avatar-preview"
                style={{ backgroundColor: selectedColor }}
              >
                {getInitials(displayName || 'You')}
              </div>
              <div className="color-swatches">
                {AVATAR_COLORS.map((color) => (
                  <button
                    key={color}
                    type="button"
                    className={`swatch ${selectedColor === color ? 'selected' : ''}`}
                    style={{ backgroundColor: color }}
                    onClick={() => setSelectedColor(color)}
                    aria-label={`Select color ${color}`}
                  />
                ))}
              </div>
            </div>
          </div>

          {error && <div className="error-banner">{error}</div>}

          <button
            type="submit"
            className="btn-primary join-btn"
            disabled={loading || !displayName.trim()}
          >
            {loading ? 'Connecting...' : 'JOIN CHAT'}
            <ArrowRight size={18} />
          </button>
        </form>

        <div className="join-qr-section">
          <div className="join-qr-header">
            <QrCode size={15} />
            <span>Scan to Join on Mobile</span>
          </div>
          <img
            src={qrImageSrc}
            alt="Scan QR code to join chat"
            className="join-qr-img"
          />
          <div className="join-qr-url">{qrTargetUrl}</div>
        </div>

        <div className="join-footer">
          <button type="button" className="link-btn" onClick={onOpenAdmin}>
            <Shield size={14} />
            Administrator Panel
          </button>
        </div>
      </div>
    </div>
  );
}
