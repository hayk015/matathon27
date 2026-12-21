import React, { useEffect, useRef, useState } from 'react';
import { Menu, QrCode, Info, Lock, Users } from 'lucide-react';
import Sidebar from './Sidebar';
import MessageList from './MessageList';
import MessageInput from './MessageInput';
import LiveUsersDrawer from './LiveUsersDrawer';
import { QRModal, GroupInfoModal, PollModal } from './Modals';
import { ChatWebSocketClient } from '../utils/ws';
import { fetchRoomInfo, uploadChatFile } from '../utils/api';

export default function ChatScreen({ sessionData, onLeave, onOpenAdmin }) {
  const [user] = useState(sessionData.user);
  const [room, setRoom] = useState(sessionData.room);
  const [messages, setMessages] = useState(sessionData.messages || []);
  const [onlineUsers, setOnlineUsers] = useState(sessionData.online_users || []);
  const [typingUsers, setTypingUsers] = useState([]);
  const [connectionStatus, setConnectionStatus] = useState('connecting');
  const [replyTo, setReplyTo] = useState(null);
  const [notice, setNotice] = useState('');

  const [showQR, setShowQR] = useState(false);
  const [showInfo, setShowInfo] = useState(false);
  const [showPoll, setShowPoll] = useState(false);
  const [showLiveUsers, setShowLiveUsers] = useState(false);
  const [mobileSidebar, setMobileSidebar] = useState(false);

  const [urls, setUrls] = useState({
    appName: 'NetPulse Group Chat',
    shareUrl: sessionData.share_url || window.location.origin,
    lanUrl: '',
    publicUrl: '',
  });

  const wsClientRef = useRef(null);

  useEffect(() => {
    fetchRoomInfo()
      .then((info) => {
        setUrls({
          appName: info.app_name || 'NetPulse Group Chat',
          shareUrl: info.share_url || window.location.origin,
          lanUrl: info.lan_url || '',
          publicUrl: info.public_url || '',
        });
      })
      .catch(() => {});
  }, []);

  useEffect(() => {
    const client = new ChatWebSocketClient({
      roomId: room?.id || 'main',
      userId: user.id,
      onStatusChange: (status) => {
        setConnectionStatus(status);
        if (status === 'kicked') {
          setNotice('You were removed from the room by the administrator.');
        }
      },
      onEvent: (event) => {
        switch (event.type) {
          case 'connected':
            setOnlineUsers(event.online_users || []);
            setTypingUsers(event.typing_users || []);
            break;

          case 'presence_update':
            setOnlineUsers(event.online_users || []);
            break;

          case 'new_message':
            setMessages((prev) => {
              if (prev.some((m) => m.id === event.message.id)) return prev;
              return [...prev, event.message];
            });
            break;

          case 'message_updated':
            setMessages((prev) =>
              prev.map((m) => (m.id === event.message.id ? event.message : m))
            );
            break;

          case 'reaction_updated':
            setMessages((prev) =>
              prev.map((m) =>
                m.id === event.message_id ? { ...m, reactions: event.reactions } : m
              )
            );
            break;

          case 'poll_updated':
            setMessages((prev) =>
              prev.map((m) =>
                m.id === event.message_id ? { ...m, poll: event.poll } : m
              )
            );
            break;

          case 'typing_update':
            setTypingUsers(event.typing_users || []);
            break;

          case 'chat_cleared':
            setMessages([]);
            setNotice('Chat history was cleared by the administrator.');
            setTimeout(() => setNotice(''), 4000);
            break;

          case 'room_status':
            setRoom((r) => ({ ...r, is_locked: event.is_locked }));
            break;

          case 'error':
          case 'info':
            setNotice(event.message);
            setTimeout(() => setNotice(''), 4000);
            break;

          case 'kicked':
            setNotice(event.reason || 'Removed by administrator.');
            break;

          default:
            break;
        }
      },
    });

    wsClientRef.current = client;
    client.connect();

    return () => {
      client.disconnect();
    };
  }, [room?.id, user.id]);

  const handleSendMessage = (content, replyToId) => {
    const clientMsgId =
      typeof crypto !== 'undefined' && crypto.randomUUID
        ? crypto.randomUUID()
        : `${Date.now()}-${Math.random().toString(36).slice(2)}`;
    wsClientRef.current?.send({
      type: 'message',
      content,
      reply_to_id: replyToId,
      client_msg_id: clientMsgId,
    });
  };

  const handleUploadFile = async ({ file, caption, replyToId, onProgress }) => {
    await uploadChatFile({
      file,
      userId: user.id,
      caption,
      replyToId,
      onProgress,
    });
  };

  const handleTyping = (isTyping) => {
    wsClientRef.current?.send({
      type: isTyping ? 'typing_start' : 'typing_stop',
    });
  };

  const handleReact = (messageId, emoji) => {
    wsClientRef.current?.send({ type: 'reaction', message_id: messageId, emoji });
  };

  const handlePin = (messageId) => {
    wsClientRef.current?.send({ type: 'pin_message', message_id: messageId });
  };

  const handleEdit = (messageId, content) => {
    wsClientRef.current?.send({ type: 'edit_message', message_id: messageId, content });
  };

  const handleDelete = (messageId) => {
    wsClientRef.current?.send({ type: 'delete_message', message_id: messageId });
  };

  const handleCreatePoll = ({ question, options, allowMultiple }) => {
    wsClientRef.current?.send({
      type: 'create_poll',
      question,
      options,
      allow_multiple: allowMultiple,
    });
  };

  const handleVotePoll = (pollId, optionIndex) => {
    wsClientRef.current?.send({
      type: 'vote_poll',
      poll_id: pollId,
      option_index: optionIndex,
    });
  };

  const handleLeave = () => {
    wsClientRef.current?.disconnect();
    sessionStorage.removeItem('netpulse_user_id');
    onLeave();
  };

  return (
    <div className="chat-layout">
      <Sidebar
        appName={urls.appName}
        room={room}
        onlineUsers={onlineUsers}
        currentUser={user}
        connectionStatus={connectionStatus}
        shareUrl={urls.shareUrl}
        onOpenQR={() => setShowQR(true)}
        onOpenInfo={() => setShowInfo(true)}
        onLeave={handleLeave}
        onOpenAdmin={onOpenAdmin}
        mobileOpen={mobileSidebar}
        onCloseMobile={() => setMobileSidebar(false)}
      />

      <main className="chat-main">
        <header className="chat-header">
          <div className="chat-header-left">
            <button
              type="button"
              className="icon-btn mobile-only"
              onClick={() => setMobileSidebar(true)}
              aria-label="Open members sidebar"
            >
              <Menu size={20} />
            </button>
            <div>
              <div className="chat-header-title">
                <span>{room?.name || 'Main Network Room'}</span>
                {room?.is_locked && (
                  <span className="locked-badge" title="Room is locked for new users">
                    <Lock size={12} /> Locked
                  </span>
                )}
              </div>
              <div className="chat-header-sub">
                {onlineUsers.length} {onlineUsers.length === 1 ? 'member' : 'members'} online
                {connectionStatus === 'reconnecting' && ' • Reconnecting...'}
              </div>
            </div>
          </div>

          <div className="chat-header-actions">
            <button
              type="button"
              className={`header-pill-btn ${showLiveUsers ? 'active' : ''}`}
              onClick={() => setShowLiveUsers((v) => !v)}
              title="View Live Users"
            >
              <Users size={16} />
              <span>Live ({onlineUsers.length})</span>
            </button>
            <button
              type="button"
              className="header-pill-btn"
              onClick={() => setShowQR(true)}
              title="Share QR Code"
            >
              <QrCode size={16} />
              <span className="desktop-only">Share QR</span>
            </button>
            <button
              type="button"
              className="header-pill-btn"
              onClick={() => setShowInfo(true)}
              title="Group Info"
            >
              <Info size={16} />
              <span className="desktop-only">Info</span>
            </button>
          </div>
        </header>

        {notice && <div className="chat-toast-banner">{notice}</div>}

        <MessageList
          messages={messages}
          currentUserId={user.id}
          typingUsers={typingUsers}
          onReply={(msg) => setReplyTo(msg)}
          onReact={handleReact}
          onPin={handlePin}
          onEdit={handleEdit}
          onDelete={handleDelete}
          onVotePoll={handleVotePoll}
        />

        <MessageInput
          onSendMessage={handleSendMessage}
          onUploadFile={handleUploadFile}
          onTyping={handleTyping}
          onOpenPoll={() => setShowPoll(true)}
          replyTo={replyTo}
          onCancelReply={() => setReplyTo(null)}
          disabled={connectionStatus === 'kicked'}
        />
      </main>

      {showQR && (
        <QRModal
          shareUrl={urls.shareUrl}
          lanUrl={urls.lanUrl}
          publicUrl={urls.publicUrl}
          onClose={() => setShowQR(false)}
        />
      )}

      {showInfo && (
        <GroupInfoModal
          room={room}
          onlineUsers={onlineUsers}
          messages={messages}
          onClose={() => setShowInfo(false)}
        />
      )}

      {showPoll && (
        <PollModal
          onCreate={handleCreatePoll}
          onClose={() => setShowPoll(false)}
        />
      )}

      <LiveUsersDrawer
        open={showLiveUsers}
        onlineUsers={onlineUsers}
        currentUserId={user.id}
        onClose={() => setShowLiveUsers(false)}
      />
    </div>
  );
}
