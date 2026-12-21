import React, { useState } from 'react';
import { Users, X, Search } from 'lucide-react';
import { getAvatarColor, getInitials } from '../utils/avatar';

export default function LiveUsersDrawer({ open, onlineUsers, currentUserId, onClose }) {
  const [query, setQuery] = useState('');

  const filtered = onlineUsers.filter((u) =>
    u.display_name.toLowerCase().includes(query.trim().toLowerCase())
  );

  return (
    <>
      {open && <div className="drawer-backdrop" onClick={onClose} />}
      <aside className={`live-users-drawer ${open ? 'open' : ''}`} aria-hidden={!open}>
        <div className="drawer-header">
          <div className="drawer-title">
            <Users size={18} />
            <span>Live Users ({onlineUsers.length})</span>
          </div>
          <button type="button" className="icon-btn" onClick={onClose} aria-label="Close live users">
            <X size={18} />
          </button>
        </div>

        <div className="drawer-search">
          <Search size={15} />
          <input
            type="text"
            placeholder="Filter live users..."
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
        </div>

        <div className="drawer-list">
          {filtered.length === 0 ? (
            <div className="drawer-empty">No matching live users.</div>
          ) : (
            filtered.map((member) => {
              const isSelf = member.user_id === currentUserId;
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
                    <div className="member-sub">Online now</div>
                  </div>
                </div>
              );
            })
          )}
        </div>
      </aside>
    </>
  );
}
