// Amazon Cognito sign-in for the AWS deployment.
// The deployment writes /wg-config.json (region + public app client id; no secrets).
// Without that file (local dev, tests) the app runs exactly as before, with no sign-in.
// The access token is kept in memory only: a page reload asks the operator to sign in again.

export type AuthConfig = Readonly<{region: string; userPoolClientId: string}>
let config: AuthConfig | null | undefined
let accessToken: string | null = null
let user: string | null = null

export async function loadAuthConfig(fetchImpl: typeof fetch = fetch): Promise<AuthConfig | null> {
  if (config !== undefined) return config
  try {
    const response = await fetchImpl('/wg-config.json', {cache:'no-store'})
    const data = response.ok ? await response.json() : null
    config = data && /^[a-z]{2}-[a-z]+-\d$/.test(data.region) && /^[a-z0-9]{10,64}$/.test(data.userPoolClientId)
      ? {region:data.region, userPoolClientId:data.userPoolClientId} : null
  } catch { config = null }
  return config
}

export class SignInError extends Error {}

export async function signIn(username: string, password: string, fetchImpl: typeof fetch = fetch): Promise<string> {
  const cfg = await loadAuthConfig(fetchImpl)
  if (!cfg) throw new SignInError('Sign-in is not configured for this deployment.')
  const response = await fetchImpl(`https://cognito-idp.${cfg.region}.amazonaws.com/`, {
    method:'POST',
    headers:{'Content-Type':'application/x-amz-json-1.1', 'X-Amz-Target':'AWSCognitoIdentityProviderService.InitiateAuth'},
    body:JSON.stringify({AuthFlow:'USER_PASSWORD_AUTH', ClientId:cfg.userPoolClientId,
      AuthParameters:{USERNAME:username, PASSWORD:password}}),
  })
  const data = await response.json().catch(() => ({}))
  if (!response.ok) throw new SignInError('Sign-in failed. Check the user name and password.')
  if (data.ChallengeName) throw new SignInError('This account needs a permanent password set by the administrator first.')
  const token = data.AuthenticationResult?.AccessToken
  if (typeof token !== 'string') throw new SignInError('Sign-in failed.')
  accessToken = token
  user = username
  return username
}

export function signOut() { accessToken = null; user = null }
export const currentToken = () => accessToken
export const currentUser = () => user
/** For tests only. */
export function resetAuth() { config = undefined; signOut() }
