/**
 * TicketHive - Configuration
 */

// Detect if running locally (not through nginx proxy)
const localPorts = ['', '80', '3000', '3001', '5500', '5501', '8080'];
const isLocalDev = localPorts.includes(window.location.port) && window.location.hostname === 'localhost';

const CONFIG = {
    // API Base URL - use localhost:8000 for local dev, /api/v1 for Docker/nginx
    API_BASE_URL: isLocalDev ? 'http://localhost:8000/api/v1' : '/api/v1',
    
    // Token storage keys
    ACCESS_TOKEN_KEY: 'tickethive_access_token',
    REFRESH_TOKEN_KEY: 'tickethive_refresh_token',
    
    // Pagination
    DEFAULT_PAGE_SIZE: 10,
    
    // Timeouts
    API_TIMEOUT: 30000, // 30 seconds
    
    // Routes
    ROUTES: {
        HOME: '/index.html',
        LOGIN: '/login.html',
        REGISTER: '/register.html',
        ORDERS: '/orders.html',
        ORDER_DETAIL: '/order.html',
        EVENT: '/event.html'
    }
};

// Freeze config to prevent modifications
Object.freeze(CONFIG);
Object.freeze(CONFIG.ROUTES);
