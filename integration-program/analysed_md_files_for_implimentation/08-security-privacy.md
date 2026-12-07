# 🔒 Security/Privacy: Comprehensive Technical Documentation

> **Archive note (2026-12-07):** Oct-2026 research on third-party projects; a historical research archive, not a Sangam current-state claim.

> **Purpose**: Detailed documentation of security patterns, privacy engineering, authentication, authorization, compliance, and security tools from multiple open-source projects.

> **Source Projects**: Agency Agents (security division), OpenMAIC, Coolify, Dify, Mem0, Crawl4AI, OmniRoute, Keploy, hindsight

---

## 📚 Table of Contents

1. [Security Agent Capabilities](#security-agent-capabilities)
2. [Authentication Patterns](#authentication-patterns)
3. [Authorization & Access Control](#authorization--access-control)
4. [Data Protection & Privacy](#data-protection--privacy)
5. [API Security](#api-security)
6. [Deployment Security](#deployment-security)
7. [Compliance Patterns](#compliance-patterns)
8. [Security Testing](#security-testing)
9. [Code Examples](#code-examples)

---

## Security Agent Capabilities

### From Agency Agents - Security Division (12+ agents)

| Agent | Specialty | Use Case |
|-------|-----------|----------|
| Security Architect | Threat modeling, secure-by-design, trust boundaries | System security models, architecture reviews, defense-in-depth |
| Application Security Engineer | SDLC security, SAST/DAST, secure code review | Securing dev lifecycle, code-level vulnerabilities |
| Penetration Tester | Authorized pentests, red team ops, exploitation | Finding exploitable weaknesses |
| Cloud Security Architect | Zero trust, cloud-native defense-in-depth | Securing cloud infrastructure |
| Incident Responder | DFIR, breach investigation, threat containment | Active breaches, forensics, crisis response |
| Threat Intelligence Analyst | Adversary tracking, campaign mapping, ATT&CK | Understanding attackers |
| Threat Detection Engineer | SIEM rules, threat hunting, ATT&CK mapping | Building detection layers |
| Senior SecOps Engineer | Secrets scanning, secure-by-default submissions | Defensive code-level security |
| Compliance Auditor | SOC 2, ISO 27001, HIPAA, PCI-DSS | Compliance certification guidance |
| Blockchain Security Auditor | Smart contract audits, exploit analysis | Contract vulnerability finding |
| AI-Generated Code Security Auditor | Security review of AI/vibe-coded apps | Hardcoded secrets, broken RLS, prompt-injection sinks |
| Secrets & Credential Hygiene Engineer | Secrets & credential lifecycle | Detection, vaulting, rotation, leak response |

### Security Architecture Patterns

**Secure-by-Design:**
```typescript
// Security-first architecture considerations
interface SecurityRequirements {
  // Authentication
  auth: {
    type: 'jwt' | 'session' | 'api-key' | 'oauth';
    providers: string[];
    mfaEnabled: boolean;
  };

  // Authorization
  authz: {
    model: 'rbac' | 'abac' | 'capability';
    adminUsers: string[];
    roleDefinitions: Role[];
  };

  // Data protection
  data: {
    encryptionAtRest: boolean;
    encryptionInTransit: boolean;
    piiEncrypted: boolean;
    dataRetentionPolicy: string;
  };

  // Network
  network: {
    rateLimiting: boolean;
    ipAllowlisting: boolean;
    corsConfigured: boolean;
    csrfProtection: boolean;
  };

  // Monitoring
  monitoring: {
    auditLogging: boolean;
    intrusionDetection: boolean;
    alerting: boolean;
    logRetention: string;
  };
}
```

---

## Authentication Patterns

### Access Code Pattern (OpenMAIC)

**Simple deployment protection:**
```typescript
// middleware.ts
import { NextResponse } from 'next/server';
import type { NextRequest } from 'next/server';

const SECURE_COOKIE_OPTIONS = {
  httpOnly: true,
  secure: process.env.NODE_ENV === 'production',
  sameSite: 'lax' as const,
  maxAge: 7 * 24 * 60 * 60, // 7 days
};

export async function middleware(request: NextRequest) {
  const accessCodeCookie = request.cookies.get('access_code')?.value;
  const expectedCode = process.env.ACCESS_CODE;

  // No code configured - no protection (dev mode warning)
  if (!expectedCode) {
    console.warn('[SECURITY] ACCESS_CODE not set - deployment is unprotected!');
    return NextResponse.next();
  }

  // Valid code - allow access
  if (accessCodeCookie === expectedCode) {
    return NextResponse.next();
  }

  // No or invalid code - show access prompt
  const url = request.nextUrl;
  if (url.pathname === '/access-code') {
    return NextResponse.next(); // Allow access-code page
  }

  return NextResponse.redirect(new URL('/access-code', request.url));
}

export const config = {
  matcher: [
    '/((?!_next/static|_next/image|favicon.ico|access-code|api/health).*)',
  ],
};
```

**Cookie setting (after valid code):**
```typescript
// app/access-code/route.ts
export async function POST(request: Request) {
  const { code } = await request.json();
  const expectedCode = process.env.ACCESS_CODE;

  if (code !== expectedCode) {
    return Response.json({ error: 'Invalid code' }, { status: 401 });
  }

  const response = NextResponse.json({ success: true });
  response.cookies.set('access_code', code, SECURE_COOKIE_OPTIONS);

  return response;
}
```

**Important security notes:**
- Long random code (16+ characters)
- Only secret guarding deployment
- All API routes gated when code set
- Rate limiting behind trusted proxy
- 7-day cookie expiry

### JWT Authentication Pattern

**From multiple projects:**
```typescript
// lib/auth/jwt.ts
import jwt from 'jsonwebtoken';
import { cookies } from 'next/headers';

const JWT_SECRET = process.env.JWT_SECRET!;
const JWT_ALGORITHM = 'HS256';
const TOKEN_EXPIRY = '7d';

interface TokenPayload {
  sub: string;           // User/owner ID
  email?: string;
  roles?: string[];
  iat?: number;
  exp?: number;
}

export function createToken(payload: Omit<TokenPayload, 'iat' | 'exp'>): string {
  return jwt.sign(payload, JWT_SECRET, { algorithm: JWT_ALGORITHM, expiresIn: TOKEN_EXPIRY });
}

export function verifyToken(token: string): TokenPayload {
  return jwt.verify(token, JWT_SECRET, { algorithms: [JWT_ALGORITHM] }) as TokenPayload;
}

export async function getCurrentUser(): Promise<TokenPayload | null> {
  const cookieStore = await cookies();
  const token = cookieStore.get('auth_token')?.value;

  if (!token) return null;

  try {
    return verifyToken(token);
  } catch {
    return null;
  }
}
```

### API Key Authentication

**From Mem0 pattern:**
```typescript
// API key header authentication
interface ApiKeyAuth {
  headerName: string;        // 'Authorization'
  prefix: string;            // 'Bearer' or custom
  validate: (key: string) => Promise<ApiKeyInfo | null>;
}

interface ApiKeyInfo {
  id: string;
  ownerId: string;
  name: string;
  scopes: string[];
  expiresAt?: Date;
  lastUsed?: Date;
}

async function authenticateApiKey(request: Request): Promise<ApiKeyInfo | null> {
  const authHeader = request.headers.get('Authorization');

  if (!authHeader) return null;

  const [prefix, key] = authHeader.split(' ');

  if (prefix !== 'Bearer') return null;

  // Validate key
  const apiKey = await validateApiKey(key);

  if (!apiKey) return null;

  // Update last used
  await updateApiKeyLastUsed(key);

  return apiKey;
}
```

**Agent API key pattern (Mem0):**
```bash
# Agent signs up (no email, no OTP)
mem0 init --agent --agent-caller claude-code

# Returns API key immediately
# Human can claim later with email
mem0 init --email user@example.com
```

---

## Authorization & Access Control

### Owner Scoping (OpenMAIC)

**Multi-tenant data isolation:**
```typescript
// lib/auth/owner.ts
interface Owner {
  type: 'anonymous' | 'shared' | 'authenticated';
  id: string;
  email?: string;
}

// Resolve owner from request
export async function resolveOwner(request: Request): Promise<Owner> {
  // 1. Check authenticated user
  const user = await authenticateUser(request);
  if (user) {
    return { type: 'authenticated', id: user.id, email: user.email };
  }

  // 2. Check access code (shared team mode)
  const accessCode = request.headers.get('x-access-code');
  if (accessCode && process.env.OWNER_MODE === 'shared') {
    return { type: 'shared', id: process.env.SHARED_OWNER_ID! };
  }

  // 3. Anonymous (per-browser cookie)
  const cookieStore = await cookies();
  let ownerId = cookieStore.get('owner_id')?.value;

  if (!ownerId) {
    ownerId = crypto.randomUUID();
    // Set cookie for future requests
  }

  return { type: 'anonymous', id: ownerId };
}

// Owner-scoped database queries
export async function getCourses(owner: Owner): Promise<Course[]> {
  if (owner.type === 'authenticated') {
    return db.courses.findMany({
      where: { ownerId: owner.id },
      orderBy: { updatedAt: 'desc' },
    });
  }

  if (owner.type === 'shared') {
    return db.courses.findMany({
      where: { sharedOwnerId: owner.id },
      orderBy: { updatedAt: 'desc' },
    });
  }

  // Anonymous - per-browser
  return db.courses.findMany({
    where: { anonymousOwnerId: owner.id },
    orderBy: { updatedAt: 'desc' },
  });
}
```

### Capability Token Pattern

**Delegated access:**
```typescript
// lib/auth/capability.ts
interface CapabilityToken {
  subject: string;        // Who can use this
  resource: string;       // What resource
  actions: string[];      // What actions allowed
  expiresAt: number;      // Unix timestamp
  issuedAt: number;
  nonce: string;          // Prevent replay
}

// Create capability token
export function createCapability(
  resource: string,
  subject: string,
  actions: string[],
  expiresIn: number = 3600
): string {
  const capability: CapabilityToken = {
    subject,
    resource,
    actions,
    expiresAt: Math.floor(Date.now() / 1000) + expiresIn,
    issuedAt: Math.floor(Date.now() / 1000),
    nonce: crypto.randomUUID(),
  };

  return jwt.sign(capability, CAPABILITY_SECRET, {
    algorithm: 'HS256',
  });
}

// Validate capability
export function validateCapability(token: string, requiredActions: string[]): CapabilityToken | null {
  try {
    const capability = jwt.verify(token, CAPABILITY_SECRET) as CapabilityToken;

    // Check expiry
    if (capability.expiresAt < Date.now() / 1000) {
      return null;
    }

    // Check actions
    const hasAllActions = requiredActions.every(action =>
      capability.actions.includes(action)
    );

    if (!hasAllActions) {
      return null;
    }

    return capability;
  } catch {
    return null;
  }
}

// Use in routes
export async function getCourse(
  courseId: string,
  capability?: string
): Promise<Course | null> {
  if (capability) {
    const cap = validateCapability(capability, ['read']);
    if (!cap) throw new UnauthorizedError();

    // Verify capability matches course
    if (cap.resource !== `course:${courseId}`) {
      throw new ForbiddenError();
    }
  }

  return db.courses.findUnique({ where: { id: courseId } });
}
```

### Role-Based Access Control (RBAC)

**From Coolify/Dify enterprise:**
```typescript
// RBAC implementation
interface Role {
  name: string;
  permissions: Permission[];
}

interface Permission {
  resource: string;
  actions: string[];
  conditions?: Record<string, unknown>;
}

const roles: Role[] = [
  {
    name: 'admin',
    permissions: [
      { resource: 'servers', actions: ['*'] },
      { resource: 'applications', actions: ['*'] },
      { resource: 'databases', actions: ['*'] },
      { resource: 'users', actions: ['*'] },
      { resource: 'settings', actions: ['*'] },
    ],
  },
  {
    name: 'developer',
    permissions: [
      { resource: 'applications', actions: ['create', 'read', 'update', 'deploy'] },
      { resource: 'databases', actions: ['read', 'connect'] },
      { resource: 'logs', actions: ['read'] },
      { resource: 'settings', actions: ['read'] },
    ],
  },
  {
    name: 'viewer',
    permissions: [
      { resource: 'applications', actions: ['read'] },
      { resource: 'databases', actions: ['read'] },
      { resource: 'logs', actions: ['read'] },
    ],
  },
];

// Permission check
function hasPermission(user: User, resource: string, action: string): boolean {
  for (const role of user.roles) {
    const permission = role.permissions.find(p => p.resource === resource);
    if (permission) {
      if (permission.actions.includes('*') || permission.actions.includes(action)) {
        // Check conditions if any
        if (permission.conditions) {
          if (evaluateConditions(permission.conditions, user, resource)) {
            return true;
          }
        } else {
          return true;
        }
      }
    }
  }

  return false;
}
```

---

## Data Protection & Privacy

### Data Encryption

**At rest:**
```typescript
// Encryption utilities
import { createCipheriv, createDecipheriv, randomBytes } from 'crypto';

const ALGORITHM = 'aes-256-gcm';
const IV_LENGTH = 16;
const AUTH_TAG_LENGTH = 16;

export function encrypt(data: string, key: Buffer): string {
  const iv = randomBytes(IV_LENGTH);
  const cipher = createCipheriv(ALGORITHM, key, iv);

  let encrypted = cipher.update(data, 'utf8', 'hex');
  encrypted += cipher.final('hex');

  const authTag = cipher.getAuthTag();

  // Return IV + auth tag + encrypted data
  return [
    iv.toString('hex'),
    authTag.toString('hex'),
    encrypted,
  ].join(':');
}

export function decrypt(encryptedData: string, key: Buffer): string {
  const [ivHex, authTagHex, encrypted] = encryptedData.split(':');

  const iv = Buffer.from(ivHex, 'hex');
  const authTag = Buffer.from(authTagHex, 'hex');

  const decipher = createDecipheriv(ALGORITHM, key, iv);
  decipher.setAuthTag(authTag);

  let decrypted = decipher.update(encrypted, 'hex', 'utf8');
  decrypted += decipher.final('utf8');

  return decrypted;
}
```

### PII Handling

**From Privacy Engineer agent:**
```typescript
// PII detection and handling
interface PIIType {
  type: 'email' | 'phone' | 'ssn' | 'credit_card' | 'address' | 'name' | string;
  pattern: RegExp;
  sensitivity: 'low' | 'medium' | 'high';
  encryptionRequired: boolean;
}

const piiTypes: PIIType[] = [
  {
    type: 'email',
    pattern: /[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}/,
    sensitivity: 'medium',
    encryptionRequired: true,
  },
  {
    type: 'ssn',
    pattern: /\d{3}-\d{2}-\d{4}/,
    sensitivity: 'high',
    encryptionRequired: true,
  },
  {
    type: 'credit_card',
    pattern: /\d{4}[-\s]?\d{4}[-\s]?\d{4}[-\s]?\d{4}/,
    sensitivity: 'high',
    encryptionRequired: true,
  },
];

// Scan for PII
export function scanForPII(data: string): PIIFinding[] {
  const findings: PIIFinding[] = [];

  for (const pii of piiTypes) {
    const matches = data.match(pii.pattern);
    if (matches) {
      findings.push({
        type: pii.type,
        sensitivity: pii.sensitivity,
        count: matches.length,
        positions: findMatchPositions(data, pii.pattern),
      });
    }
  }

  return findings;
}

// Anonymize data
export function anonymizePII(data: string): string {
  let anonymized = data;

  for (const pii of piiTypes) {
    anonymized = anonymized.replace(pii.pattern, `[REDACTED_${pii.type.toUpperCase()}]`);
  }

  return anonymized;
}
```

### Data Minimization

**From Privacy Engineer agent:**
```typescript
// Data retention policies
interface DataRetentionPolicy {
  dataType: string;
  retentionPeriod: string;  // e.g., '30d', '90d', '1y', 'indefinite'
  deleteOnRequest: boolean;
  archiveBeforeDelete: boolean;
}

const retentionPolicies: DataRetentionPolicy[] = [
  {
    dataType: 'session_data',
    retentionPeriod: '90d',
    deleteOnRequest: true,
    archiveBeforeDelete: false,
  },
  {
    dataType: 'audit_logs',
    retentionPeriod: '1y',
    deleteOnRequest: false,
    archiveBeforeDelete: true,
  },
  {
    dataType: 'user_preferences',
    retentionPeriod: 'indefinite',
    deleteOnRequest: true,
    archiveBeforeDelete: false,
  },
];

// Implement data deletion (for DSAR/GDPR)
export async function deleteUserData(userId: string, dataType?: string): Promise<DeleteResult> {
  const results: DeleteResult = {
    deleted: [],
    failed: [],
    skipped: [],
  };

  const policies = dataType
    ? retentionPolicies.filter(p => p.dataType === dataType)
    : retentionPolicies;

  for (const policy of policies) {
    if (policy.deleteOnRequest || dataType) {
      try {
        await deleteUserDataOfType(userId, policy.dataType);
        results.deleted.push(policy.dataType);
      } catch (error) {
        results.failed.push({ type: policy.dataType, error });
      }
    } else {
      results.skipped.push(policy.dataType);
    }
  }

  return results;
}
```

---

## API Security

### Rate Limiting

**From multiple projects:**
```typescript
// Rate limiting middleware
interface RateLimitConfig {
  windowMs: number;      // Time window
  maxRequests: number;   // Max requests per window
  keyGenerator?: (req: Request) => string;
  handler?: (req: Request, res: Response, next: NextFunction) => void;
}

export function rateLimit(config: RateLimitConfig) {
  const requests = new Map<string, { count: number; resetTime: number }>();

  return async (request: Request, response: Response, next: () => void) => {
    const key = config.keyGenerator
      ? config.keyGenerator(request)
      : request.ip;

    const now = Date.now();
    const record = requests.get(key);

    if (!record || now > record.resetTime) {
      // New window
      requests.set(key, {
        count: 1,
        resetTime: now + config.windowMs,
      });
      response.headers.set('X-RateLimit-Limit', String(config.maxRequests));
      response.headers.set('X-RateLimit-Remaining', String(config.maxRequests - 1));
      response.headers.set('X-RateLimit-Reset', String(Math.ceil(record.resetTime / 1000)));
      return next();
    }

    if (record.count >= config.maxRequests) {
      // Rate limit exceeded
      response.headers.set('Retry-After', String(Math.ceil((record.resetTime - now) / 1000)));
      response.headers.set('X-RateLimit-Limit', String(config.maxRequests));
      response.headers.set('X-RateLimit-Remaining', '0');
      response.headers.set('X-RateLimit-Reset', String(Math.ceil(record.resetTime / 1000)));

      if (config.handler) {
        return config.handler(request, response, next);
      }

      return Response.json(
        { error: 'Too many requests' },
        { status: 429 }
      );
    }

    // Increment count
    record.count++;
    response.headers.set('X-RateLimit-Limit', String(config.maxRequests));
    response.headers.set('X-RateLimit-Remaining', String(config.maxRequests - record.count));
    response.headers.set('X-RateLimit-Reset', String(Math.ceil(record.resetTime / 1000)));

    return next();
  };
}
```

### Request Validation

**From OpenMAIC:**
```typescript
// Request validation with Zod
import { z } from 'zod';

// Validate input
const createCourseSchema = z.object({
  title: z.string().min(1).max(200),
  topic: z.string().min(1).max(1000).optional(),
  style: z.enum(['lecture', 'workshop', 'interactive', 'deep_dive']).optional(),
  materials: z.array(z.string().url()).optional(),
  voiceId: z.string().optional(),
});

// Validate with error handling
export async function validateRequest<T>(
  schema: z.ZodSchema<T>,
  data: unknown
): Promise<{ success: true; data: T } | { success: false; errors: ZodError }> {
  try {
    const result = schema.parse(data);
    return { success: true, data: result };
  } catch (error) {
    if (error instanceof z.ZodError) {
      return { success: false, errors: error };
    }
    throw error;
  }
}

// API route with validation
app.post('/api/courses', async (request: Request) => {
  // Parse body
  const body = await request.json();

  // Validate
  const validation = validateRequest(createCourseSchema, body);

  if (!validation.success) {
    return Response.json(
      {
        error: 'Validation failed',
        details: validation.errors.issues.map(issue => ({
          field: issue.path.join('.'),
          message: issue.message,
        })),
      },
      { status: 400 }
    );
  }

  // Process valid data
  const course = await createCourse(validation.data);

  return Response.json({ course }, { status: 201 });
});
```

### CORS Configuration

```typescript
// CORS middleware
import { NextResponse } from 'next/server';

const CORS_CONFIG = {
  allowedOrigins: process.env.ALLOWED_ORIGINS?.split(',').map(o => o.trim()) || [
    'http://localhost:3000',
    'http://localhost:3001',
  ],
  allowedMethods: ['GET', 'POST', 'PUT', 'PATCH', 'DELETE', 'OPTIONS'],
  allowedHeaders: ['Content-Type', 'Authorization', 'X-Requested-With'],
  exposeHeaders: ['X-RateLimit-Limit', 'X-RateLimit-Remaining', 'X-RateLimit-Reset'],
  maxAge: 86400, // 24 hours
  credentials: true,
};

export function corsMiddleware(request: Request) {
  const origin = request.headers.get('Origin');

  // Handle preflight
  if (request.method === 'OPTIONS') {
    const response = new Response(null, {
      status: 200,
      headers: {
        'Access-Control-Allow-Origin': allowsOrigin(origin),
        'Access-Control-Allow-Methods': CORS_CONFIG.allowedMethods.join(', '),
        'Access-Control-Allow-Headers': CORS_CONFIG.allowedHeaders.join(', '),
        'Access-Control-Expose-Headers': CORS_CONFIG.exposeHeaders.join(', '),
        'Access-Control-Max-Age': String(CORS_CONFIG.maxAge),
        'Access-Control-Allow-Credentials': String(CORS_CONFIG.credentials),
      },
    });

    return response;
  }

  // Normal request - add CORS headers
  const response = NextResponse.next();
  response.headers.set('Access-Control-Allow-Origin', allowsOrigin(origin));
  response.headers.set('Access-Control-Expose-Headers', CORS_CONFIG.exposeHeaders.join(', '));

  return response;
}

function allowsOrigin(origin: string | null): string | boolean {
  if (!origin) return false;

  if (CORS_CONFIG.allowedOrigins.includes('*')) return '*';

  if (CORS_CONFIG.allowedOrigins.includes(origin)) return origin;

  // Check for pattern matches
  for (const allowed of CORS_CONFIG.allowedOrigins) {
    if (allowed.startsWith('*.')) {
      const domain = allowed.slice(2);
      if (origin.endsWith(domain) || origin === domain) {
        return origin;
      }
    }
  }

  return false;
}
```

---

## Deployment Security

### Docker Security

**From Coolify/Crawl4AI:**
```yaml
# Secure Docker configuration
version: '3.8'

services:
  app:
    image: myapp:latest
    # Run as non-root user
    user: "1000:1000"

    # Read-only root filesystem where possible
    read_only: true
    tmpfs:
      - /tmp

    # Capabilities
    cap_drop:
      - ALL
    cap_add:
      - NET_BIND_SERVICE

    # Security options
    security_opt:
      - no-new-privileges:true

    # Resource limits
    deploy:
      resources:
        limits:
          cpus: '0.5'
          memory: 512M
        reservations:
          cpus: '0.25'
          memory: 256M

    # Network
    expose:
      - "3000"
    # Don't publish to host unless needed
    # ports:
    #   - "3000:3000"

    # Secrets from env file, not hardcoded
    env_file:
      - .env.production
    environment:
      - NODE_ENV=production

    # Health check
    healthcheck:
      test: ["CMD", "curl", "-f", "http://localhost:3000/health"]
      interval: 30s
      timeout: 10s
      retries: 3
      start_period: 40s

    volumes:
      - app_data:/app/data
      # Don't mount sensitive paths
      # - ./config:/app/config  # Bad: exposes config

volumes:
  app_data:
    driver: local
```

### Secret Management

**Best practices from projects:**
```bash
# .env.example (committed)
DATABASE_URL=postgres://user:password@host:5432/db
API_KEY=your-api-key-here
ACCESS_CODE=change-me-in-production

# .env.local (gitignored)
DATABASE_URL=postgres://realuser:realpassword@realhost:5432/realdb
API_KEY=sk-real-key-here
ACCESS_CODE=real-secret-code

# Production secrets (from secrets manager, not .env)
# AWS Secrets Manager, HashiCorp Vault, etc.
```

**From OpenMAIC:**
- Credentials in `.env.local` (gitignored)
- Referenced in `openmaic.yml` via `${VAR}`
- Never committed to repository
- Different for dev/production

### Access Control for Deployments

**From Coolify:**
- SSH-based server connections
- Team-based access controls
- Environment variable/secrets management
- Database credential generation
- Backup encryption

---

## Compliance Patterns

### Compliance Frameworks (from Agency Agents)

| Framework | Focus | Key Requirements |
|-----------|-------|------------------|
| SOC 2 | Security, availability, processing integrity, confidentiality, privacy | Controls, monitoring, documentation |
| ISO 27001 | Information security management | ISMS, risk assessment, controls |
| HIPAA | Healthcare data protection | PHI protection, access controls, audit logs |
| PCI-DSS | Payment card data | Cardholder data protection, network security |
| GDPR | EU data protection | Consent, data subject rights, breach notification |
| FedRAMP | US government cloud | NIST 800-53, ATO process, continuous monitoring |

### Audit Logging

**From multiple projects:**
```typescript
// Audit log structure
interface AuditLogEntry {
  id: string;
  timestamp: Date;
  userId?: string;
  action: string;
  resource: string;
  resourceId: string;
  oldValue?: Record<string, unknown>;
  newValue?: Record<string, unknown>;
  ipAddress?: string;
  userAgent?: string;
  metadata?: Record<string, unknown>;
}

// Audit logging service
class AuditLogService {
  async log(entry: Omit<AuditLogEntry, 'id' | 'timestamp'>): Promise<void> {
    const logEntry: AuditLogEntry = {
      ...entry,
      id: crypto.randomUUID(),
      timestamp: new Date(),
    };

    // Write to audit log (append-only, immutable)
    await db.auditLogs.create({
      data: logEntry,
    });

    // Also write to immutable storage (S3 with Object Lock, etc.)
    await writeToImmutableStorage(logEntry);
  }

  async query(filters: AuditLogFilters): Promise<AuditLogEntry[]> {
    return db.auditLogs.findMany({
      where: filters,
      orderBy: { timestamp: 'desc' },
      limit: 1000,
    });
  }
}

// Example usage
await auditLog.log({
  userId: user.id,
  action: 'course.update',
  resource: 'course',
  resourceId: course.id,
  oldValue: { title: oldTitle },
  newValue: { title: newTitle },
  ipAddress: request.ip,
  userAgent: request.headers.get('User-Agent'),
});
```

---

## Security Testing

### From Keploy (API Testing)

**API Testing capabilities:**
- Test case generation
- Request/response validation
- Mocking
- Integration testing

**Testing patterns:**
```typescript
// API test example
import { Keploy } from '@keploy/sdk';

const keploy = new Keploy();

describe('API Tests', () => {
  it('should create a course', async () => {
    const response = await fetch('/api/courses', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        title: 'Test Course',
        topic: 'Testing',
      }),
    });

    expect(response.status).toBe(201);

    const data = await response.json();
    expect(data.course.title).toBe('Test Course');
    expect(data.course.id).toBeDefined();
  });
});
```

### Security Scanning

**From various projects:**
- Secrets scanning (pre-commit hooks)
- Dependency vulnerability scanning
- SAST (Static Application Security Testing)
- DAST (Dynamic Application Security Testing)

**Pre-commit secrets scanning:**
```yaml
# .pre-commit-config.yaml
repos:
  - repo: https://github.com/gitleaks/gitleaks
    rev: v8.18.1
    hooks:
      - id: gitleaks
```

---

## Code Examples

### Complete Authentication Flow
```typescript
// app/api/auth/[...auth]/route.ts
import { NextRequest, NextResponse } from 'next/server';
import { cookies } from 'next/headers';
import { createToken, verifyToken } from '@/lib/auth/jwt';
import { db } from '@/lib/db';

// Login
export async function POST(request: NextRequest) {
  const { email, password } = await request.json();

  // Validate input
  if (!email || !password) {
    return NextResponse.json(
      { error: 'Email and password required' },
      { status: 400 }
    );
  }

  // Find user
  const user = await db.users.findUnique({
    where: { email },
  });

  if (!user || !await verifyPassword(password, user.passwordHash)) {
    // Generic error (don't reveal if email exists)
    return NextResponse.json(
      { error: 'Invalid credentials' },
      { status: 401 }
    );
  }

  // Create session
  const token = createToken({
    sub: user.id,
    email: user.email,
    roles: user.roles,
  });

  const response = NextResponse.json({
    user: {
      id: user.id,
      email: user.email,
      roles: user.roles,
    },
  });

  // Set secure cookie
  response.cookies.set('auth_token', token, {
    httpOnly: true,
    secure: process.env.NODE_ENV === 'production',
    sameSite: 'lax',
    maxAge: 7 * 24 * 60 * 60, // 7 days
    path: '/',
  });

  return response;
}

// Logout
export async function DELETE() {
  const cookieStore = await cookies();
  const response = NextResponse.json({ success: true });

  cookieStore.delete('auth_token');

  return response;
}

// Get current user
export async function GET() {
  const cookieStore = await cookies();
  const token = cookieStore.get('auth_token')?.value;

  if (!token) {
    return NextResponse.json(
      { user: null },
      { status: 401 }
    );
  }

  try {
    const payload = verifyToken(token);
    const user = await db.users.findUnique({
      where: { id: payload.sub },
      select: { id: true, email: true, roles: true },
    });

    return NextResponse.json({ user });
  } catch {
    return NextResponse.json(
      { error: 'Invalid token' },
      { status: 401 }
    );
  }
}
```

### Secure API Route
```typescript
// app/api/courses/[id]/route.ts
import { NextRequest, NextResponse } from 'next/server';
import { cookies } from 'next/headers';
import { verifyToken } from '@/lib/auth/jwt';
import { getCourse, updateCourse, deleteCourse } from '@/lib/db/courses';
import { z } from 'zod';

// Authentication middleware
async function requireAuth(request: NextRequest) {
  const cookieStore = await cookies();
  const token = cookieStore.get('auth_token')?.value;

  if (!token) {
    throw new AuthError('Not authenticated');
  }

  try {
    return verifyToken(token);
  } catch {
    throw new AuthError('Invalid token');
  }
}

// Authorization check
function requireOwnership(user: TokenPayload, resourceOwnerId: string) {
  if (user.sub !== resourceOwnerId) {
    throw new AuthError('Not authorized', 403);
  }
}

// Route handlers
export async function GET(
  request: NextRequest,
  { params }: { params: Promise<{ id: string }> }
) {
  try {
    const { id } = await params;
    const user = await requireAuth(request);

    const course = await getCourse(id, user.sub);

    if (!course) {
      return NextResponse.json(
        { error: 'Course not found' },
        { status: 404 }
      );
    }

    return NextResponse.json({ course });
  } catch (error) {
    if (error instanceof AuthError) {
      return NextResponse.json(
        { error: error.message },
        { status: error.status }
      );
    }
    console.error('GET course error:', error);
    return NextResponse.json(
      { error: 'Internal server error' },
      { status: 500 }
    );
  }
}

export async function PATCH(
  request: NextRequest,
  { params }: { params: Promise<{ id: string }> }
) {
  try {
    const { id } = await params;
    const user = await requireAuth(request);

    // Validate input
    const body = await request.json();
    const schema = z.object({
      title: z.string().min(1).max(200).optional(),
      topic: z.string().max(1000).optional(),
    });

    const validation = schema.safeParse(body);
    if (!validation.success) {
      return NextResponse.json(
        { error: 'Invalid input', details: validation.error.issues },
        { status: 400 }
      );
    }

    const course = await getCourse(id, user.sub);
    if (!course) {
      return NextResponse.json(
        { error: 'Course not found' },
        { status: 404 }
      );
    }

    requireOwnership(user, course.ownerId);

    const updated = await updateCourse(id, user.sub, validation.data);

    return NextResponse.json({ course: updated });
  } catch (error) {
    if (error instanceof AuthError) {
      return NextResponse.json(
        { error: error.message },
        { status: error.status }
      );
    }
    console.error('PATCH course error:', error);
    return NextResponse.json(
      { error: 'Internal server error' },
      { status: 500 }
    );
  }
}

export async function DELETE(
  request: NextRequest,
  { params }: { params: Promise<{ id: string }> }
) {
  try {
    const { id } = await params;
    const user = await requireAuth(request);

    const course = await getCourse(id, user.sub);
    if (!course) {
      return NextResponse.json(
        { error: 'Course not found' },
        { status: 404 }
      );
    }

    requireOwnership(user, course.ownerId);

    await deleteCourse(id, user.sub);

    return NextResponse.json({ success: true });
  } catch (error) {
    if (error instanceof AuthError) {
      return NextResponse.json(
        { error: error.message },
        { status: error.status }
      );
    }
    console.error('DELETE course error:', error);
    return NextResponse.json(
      { error: 'Internal server error' },
      { status: 500 }
    );
  }
}
```

### Security Headers
```typescript
// middleware.ts - Security headers
import { NextResponse } from 'next/server';
import type { NextRequest } from 'next/server';

export function securityHeadersMiddleware(request: NextRequest) {
  const response = NextResponse.next();

  // Security headers
  response.headers.set('X-Frame-Options', 'DENY');
  response.headers.set('X-Content-Type-Options', 'nosniff');
  response.headers.set('X-XSS-Protection', '1; mode=block');
  response.headers.set('Referrer-Policy', 'strict-origin-when-cross-origin');
  response.headers.set('Permissions-Policy', 'geolocation=(), microphone=(), camera=()');

  // CSP (adjust based on needs)
  response.headers.set('Content-Security-Policy', [
    "default-src 'self'",
    "script-src 'self' 'unsafe-inline' 'unsafe-eval' https://cdn.example.com",
    "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com",
    "img-src 'self' data: https:",
    "font-src 'self' https://fonts.gstatic.com",
    "connect-src 'self' wss: https://api.example.com",
    "frame-ancestors 'none'",
  ].join('; '));

  return response;
}
```

### Secrets Detection
```typescript
// scripts/check-secrets.ts
import { readFileSync, readdirSync } from 'fs';
import { join } from 'path';

interface SecretPattern {
  name: string;
  pattern: RegExp;
  severity: 'low' | 'medium' | 'high';
}

const secretPatterns: SecretPattern[] = [
  {
    name: 'AWS Access Key',
    pattern: /AKIA[0-9A-Z]{16}/,
    severity: 'high',
  },
  {
    name: 'AWS Secret Key',
    pattern: /(?i)aws(.{0,20})?(?-i)['\"][0-9a-zA-Z\/+]{40}['\"]/,
    severity: 'high',
  },
  {
    name: 'GitHub Token',
    pattern: /gh[pousr]_[A-Za-z0-9_]{36,}/,
    severity: 'high',
  },
  {
    name: 'Generic API Key',
    pattern: /(?:api[_-]?key|secret|token|password|passwd|auth)[:=\s]+['"]?[a-zA-Z0-9_\-]{20,}['"]?/i,
    severity: 'medium',
  },
  {
    name: 'Private Key',
    pattern: /-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----|ProcType|DEK-Info/m,
    severity: 'high',
  },
];

function scanFile(filePath: string): SecretFinding[] {
  const findings: SecretFinding[] = [];
  const content = readFileSync(filePath, 'utf8');

  for (const pattern of secretPatterns) {
    const matches = content.matchAll(pattern.pattern);

    for (const match of matches) {
      findings.push({
        file: filePath,
        pattern: pattern.name,
        severity: pattern.severity,
        match: match[0],
        line: content.substring(0, match.index).split('\n').length,
        column: match.index! - content.lastIndexOf('\n', match.index!),
      });
    }
  }

  return findings;
}

function scanDirectory(dir: string): SecretFinding[] {
  const findings: SecretFinding[] = [];

  const entries = readdirSync(dir, { withFileTypes: true });

  for (const entry of entries) {
    const path = join(dir, entry.name);

    if (entry.isDirectory()) {
      if (!entry.name.startsWith('.') && entry.name !== 'node_modules') {
        findings.push(...scanDirectory(path));
      }
    } else if (entry.isFile()) {
      const ext = entry.name.split('.').pop();
      if (['js', 'ts', 'json', 'yml', 'yaml', 'env', 'cfg', 'conf', 'ini'].includes(ext || '')) {
        findings.push(...scanFile(path));
      }
    }
  }

  return findings;
}

// Run check
const findings = scanDirectory(process.cwd());

if (findings.length > 0) {
  console.error('🚨 Secrets detected!\n');

  for (const finding of findings) {
    console.error(`[${finding.severity.toUpperCase()}] ${finding.pattern}`);
    console.error(`  File: ${finding.file}`);
    console.error(`  Line: ${finding.line}:${finding.column}`);
    console.error(`  Match: ${finding.match.substring(0, 50)}...\n`);
  }

  process.exit(1);
} else {
  console.log('✅ No secrets detected');
  process.exit(0);
}
```

---

## 📊 Security Technology Comparison

| Feature | OpenMAIC | Coolify | Dify | Mem0 | Recommendations |
|---------|----------|---------|------|------|-----------------|
| **Auth Method** | Access code + custom | Laravel auth + JWT | Multiple options | API keys | JWT + API keys |
| **Authorization** | Owner scoping + capability | RBAC (enterprise) | RBAC (enterprise) | API key scopes | Owner scoping + RBAC |
| **Data Protection** | Configurable | Encrypted backups | Configurable | Configurable | Encryption at rest + transit |
| **Audit Logging** | Basic | Comprehensive | Comprehensive | Basic | Essential for production |
| **Rate Limiting** | Behind proxy | Built-in | Built-in | API level | Essential |
| **Input Validation** | Zod schemas | Laravel validation | Zod/validation | Pydantic | Schema validation |
| **CORS** | Configurable | Configurable | Configurable | Configurable | Strict origins |
| **Security Headers** | Basic | Comprehensive | Comprehensive | Basic | CSP, X-Frame-Options, etc. |
| **Compliance Features** | Minimal | Enterprise options | Enterprise options | Basic | Add for production |

---

## 🔑 Key Takeaways for Sangam

### Authentication
1. **Access code for simple deployments** (quick, low friction)
2. **JWT for user authentication** (stateless, scalable)
3. **API keys for service-to-service** (with scopes)
4. **Support OAuth for major providers** (when needed)

### Authorization
1. **Owner scoping for multi-tenancy** (data isolation)
2. **RBAC for team/organization** (roles and permissions)
3. **Capability tokens for delegation** (time-limited access)
4. **Row-level security** (database-level enforcement)

### Data Protection
1. **Encrypt sensitive data at rest** (PII, credentials)
2. **TLS for all communication** (HTTPS everywhere)
3. **Data minimization** (collect only what's needed)
4. **Retention policies** (automated cleanup)
5. **Right to deletion** (GDPR/privacy compliance)

### API Security
1. **Rate limiting** (per-user, per-IP)
2. **Input validation** (Zod/Pydantic schemas)
3. **CORS configuration** (strict origin allowlist)
4. **Security headers** (CSP, X-Frame-Options, etc.)
5. **Request signing** (for sensitive operations)

### Deployment Security
1. **Docker with security options** (non-root, cap_drop, read_only)
2. **Secrets management** (not in code/config)
3. **Health checks** (with appropriate endpoints)
4. **Resource limits** (CPU, memory)
5. **Network segmentation** (internal vs external)

### Compliance & Audit
1. **Audit logging** (immutable, comprehensive)
2. **Access logs** (who accessed what)
3. **Change tracking** (what changed)
4. **Data export** (for data subject requests)
5. **Document controls** (for audits)

---

*This documentation captures security/privacy patterns from multiple open-source projects for integration into Sangam.*
