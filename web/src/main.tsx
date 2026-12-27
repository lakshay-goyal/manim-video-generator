import './index.css';

import { lazy, StrictMode, Suspense } from 'react';
import { createRoot } from 'react-dom/client';
import { BrowserRouter, Route, Routes } from 'react-router';

import { RequireUser } from '@/components/require-user';
import { HomePage } from '@/pages/home-page';
import { LoginPage } from '@/pages/login-page';

const ChatPage = lazy(() => import('@/pages/chat-page').then((m) => ({ default: m.ChatPage })));

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <BrowserRouter>
      <Suspense>
        <Routes>
          <Route
            path="/c/:chatId"
            element={
              <RequireUser>
                <ChatPage />
              </RequireUser>
            }
          />
          <Route path="/login" element={<LoginPage key="login" mode="login" />} />
          <Route path="/signup" element={<LoginPage key="signup" mode="signup" />} />
          <Route path="*" element={<HomePage />} />
        </Routes>
      </Suspense>
    </BrowserRouter>
  </StrictMode>,
);
