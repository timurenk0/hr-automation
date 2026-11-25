import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import App from './App.tsx'
import Header from './COMPONENTS/Header.tsx'
import { ThemeProvider, CssBaseline } from "@mui/material"
import { theme } from './theme.ts'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'

const queryClient = new QueryClient();

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <ThemeProvider theme={theme}>
      <CssBaseline />
        <QueryClientProvider client={queryClient}>
          <div className="flex flex-col h-screen w-screen overflow-x-hidden bg-gray-200">
            <Header />
            <main className="flex-1 px-4 py-2 w-full min-h-0 overflow-hidden ">
              <App />
            </main>
          </div>
        </QueryClientProvider>
    </ThemeProvider>
  </StrictMode>,
)
