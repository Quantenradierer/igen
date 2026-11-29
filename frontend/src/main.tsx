import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { createBrowserRouter, RouterProvider } from 'react-router'
import { ApiError } from './lib/api'
import App from './App'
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
      retry: (count, error) => !(error instanceof ApiError && error.status < 500) && count < 2,
      staleTime: 10_000,
    },
  },
})

const router = createBrowserRouter([
  { path: '/anmelden', element: <LoginPage /> },
  {
    path: '/',
    element: <App />,
    children: [
      { index: true, element: <CreatePage /> },
      { path: 'werkzeuge', element: <ToolsPage /> },
      { path: 'galerie', element: <GalleryPage /> },
      { path: 'papierkorb', element: <GalleryPage trash /> },
      { path: 'bild/:id', element: <ImagePage /> },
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
