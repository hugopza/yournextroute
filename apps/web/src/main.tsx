import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { createBrowserRouter, RouterProvider } from 'react-router'
import Root from './Root'
import '@fontsource-variable/inter'
import './index.css'

// A data router (rather than <BrowserRouter>) so pages can block navigation with unsaved changes.
const router = createBrowserRouter([{ path: '*', element: <Root /> }])

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <RouterProvider router={router} />
  </StrictMode>,
)
