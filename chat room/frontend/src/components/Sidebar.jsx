import React, { useState } from 'react';
import {
  Users,
  QrCode,
  Link as LinkIcon,
  Info,
  Check,
  LogOut,
  Shield,
  Wifi,
  WifiOff,
  X,
} from 'lucide-react';
import { getAvatarColor, getInitials } from '../utils/avatar';

export default function Sidebar({
  appName,
  room,
  onlineUsers,
  currentUser,
  connectionStatus,
  shareUrl,
  onOpenQR,
  onOpenInfo,
  onLeave,
  onOpenAdmin,
  mobileOpen,
  onCloseMobile,
}) {
  const [copied, setCopied] = useState(false);

  const handleCopyLink = async () => {
    const url = shareUrl || window.location.origin;
    try {
      await navigator.clipboard.writeText(url);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      window.prompt('Copy invitation link:', url);
    }
  };

  const statusLabel = {
    connected: 'Connected',
    connecting: 'Connecting...',
    reconnecting: 'Reconnecting...',
    disconnected: 'Disconnected',
    kicked: 'Removed',
  }[connectionStatus] || 'Connecting...';

  const isOnline = connectionStatus === 'connected';

  return (
    <>
      {mobileOpen && <div className="sidebar-backdrop" onClick={onCloseMobile} />}
      <aside className={`chat-sidebar ${mobileOpen ? 'open' : ''}`}>
        <div className="sidebar-top">
          <div className="sidebar-brand">
            <span className="brand-title">{appName}</span>
            <button
              type="button"
              className="icon-btn mobile-only"
              onClick={onCloseMobile}
              aria-label="Close sidebar"
            >
              <X size={18} />
            </button>
          </div>

          <div className="sidebar-room-card">
            <div className="room-card-title">{room?.name || 'Main Network Room'}</div>
            <div className="room-card-meta">
              <span className={`conn-dot ${isOnline ? 'online' : 'offline'}`} />
              <span>{statusLabel}</span>
              <span className="meta-sep">•</span>
              <span>{onlineUsers.length} online</span>
            </div>
          </div>

          <div className="sidebar-actions">
            <button type="button" className="sidebar-action-btn" onClick={onOpenInfo}>
              <Info size={16} />
              <span>Group Info</span>
            </button>
            <button type="button" className="sidebar-action-btn" onClick={onOpenQR}>
              <QrCode size={16} />
              <span>QR Code</span>
            </button>
            <button type="button" className="sidebar-action-btn" onClick={handleCopyLink}>
              {copied ? <Check size={16} /> : <LinkIcon size={16} />}
              <span>{copied ? 'Link Copied' : 'Copy Invite Link'}</span>
            </button>
          </div>
        </div>

        <div className="sidebar-members-header">
          <Users size={15} />
          <span>Online Members ({onlineUsers.length})</span>
        </div>

        <div className="sidebar-members-list">
          {onlineUsers.map((member) => {
            const isSelf = member.user_id === currentUser?.id;
            const bg = getAvatarColor(member.display_name, member.avatar);
            return (
              <div key={member.user_id} className="member-item">
                <div className="member-avatar" style={{ backgroundColor: bg }}>
                  {getInitials(member.display_name)}
                  <span className="member-online-dot" />
                </div>
                <div className="member-info">
                  <div className="member-name">
                    {member.display_name}
                    {isSelf && <span className="you-badge">You</span>}
                  </div>
                  <div className="member-sub">Active connection</div>
                </div>
              </div>
            );
          })}
        </div>

        <div className="sidebar-footer">
          <div className="conn-status-footer">
            {isOnline ? <Wifi size={14} /> : <WifiOff size={14} />}
            <span>{statusLabel}</span>
          </div>
          <div className="sidebar-footer-btns">
            <button type="button" className="footer-btn" onClick={onOpenAdmin} title="Admin Panel">
              <Shield size={15} />
              <span>Admin</span>
            </button>
            <button type="button" className="footer-btn danger" onClick={onLeave} title="Leave Chat">
              <LogOut size={15} />
              <span>Leave</span>
            </button>
          </div>
        </div>
      </aside>
    </>
  );
}
