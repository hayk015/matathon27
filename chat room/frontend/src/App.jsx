import React, { useEffect, useState } from 'react';
import JoinScreen from './components/JoinScreen';
import ChatScreen from './components/ChatScreen';
import AdminDashboard from './components/AdminDashboard';
import { joinChatRoom } from './utils/api';

export default function App() {
  const [view, setView] = useState(() =>
    window.location.pathname.startsWith('/admin') ? 'admin' : 'join'
  );
  const [sessionData, setSessionData] = useState(null);

  useEffect(() => {
    const onPopState = () => {
      if (window.location.pathname.startsWith('/admin')) {
        setView('admin');
      } else if (sessionData) {
        setView('chat');
      } else {
        setView('join');
      }
    };
    window.addEventListener('popstate', onPopState);
    return () => window.removeEventListener('popstate', onPopState);
  }, [sessionData]);

  // Re-attach session on page refresh if user was already in chat
  useEffect(() => {
    const savedId = sessionStorage.getItem('netpulse_user_id');
    const savedName = sessionStorage.getItem('netpulse_user_name');
    const savedAvatar = sessionStorage.getItem('netpulse_user_avatar') || '';
    const inChat = sessionStorage.getItem('netpulse_in_chat') === '1';

    if (inChat && savedId && savedName && !sessionData && view !== 'admin') {
      joinChatRoom({ displayName: savedName, avatar: savedAvatar, userId: savedId })
        .then((data) => {
          setSessionData(data);
          setView('chat');
        })
        .catch(() => {
          sessionStorage.removeItem('netpulse_in_chat');
        });
    }
  }, [sessionData, view]);

  const openAdmin = () => {
    window.history.pushState({}, '', '/admin');
    setView('admin');
  };

  const backFromAdmin = () => {
    window.history.pushState({}, '', '/');
    setView(sessionData ? 'chat' : 'join');
  };

  const handleJoined = (data) => {
    sessionStorage.setItem('netpulse_in_chat', '1');
    setSessionData(data);
    setView('chat');
  };

  const handleLeave = () => {
    sessionStorage.removeItem('netpulse_in_chat');
    setSessionData(null);
    setView('join');
  };

  if (view === 'admin') {
    return <AdminDashboard onBackToChat={backFromAdmin} />;
  }

  if (view === 'chat' && sessionData) {
    return (
      <ChatScreen
        sessionData={sessionData}
        onLeave={handleLeave}
        onOpenAdmin={openAdmin}
      />
    );
  }

  return <JoinScreen onJoined={handleJoined} onOpenAdmin={openAdmin} />;
}
