import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { createBrowserRouter, RouterProvider, useParams } from 'react-router'
import { ApiError } from './lib/api'
import App from './App'
import ChatPage from './pages/ChatPage'
import CreatePage from './pages/CreatePage'
import GalleryPage from './pages/GalleryPage'
import ImagePage from './pages/ImagePage'
import InfoPage from './pages/InfoPage'
import LoginPage from './pages/LoginPage'
import SettingsPage from './pages/SettingsPage'
import ToolsPage from './pages/ToolsPage'
import './index.css'

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      // Retry network errors (status 0) and 5xx, not client errors.
      retry: (count, error) => !(error instanceof ApiError && error.status > 0 && error.status < 500) && count < 2,
      staleTime: 10_000,
    },
  },
})

/** Remount per image so per-image state (errors, selected quadrant, "gestartet") never carries over. */
function ImageRoute() {
  return <ImagePage key={useParams().id} />
}

const router = createBrowserRouter([
  { path: '/anmelden', element: <LoginPage /> },
  {
    path: '/',
    element: <App />,
    children: [
      { index: true, element: <ChatPage /> },
      { path: 'profi', element: <CreatePage /> },
      { path: 'werkzeuge', element: <ToolsPage /> },
      { path: 'galerie', element: <GalleryPage /> },
      { path: 'papierkorb', element: <GalleryPage trash /> },
      { path: 'bild/:id', element: <ImageRoute /> },
      { path: 'info', element: <InfoPage /> },
      { path: 'einstellungen', element: <SettingsPage /> },
    ],
  },
])

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <RouterProvider router={router} />
    </QueryClientProvider>
  </StrictMode>,
)
