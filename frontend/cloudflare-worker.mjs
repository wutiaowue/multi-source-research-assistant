export default {
  async fetch(request, env) {
    const url = new URL(request.url)
    if (!/^\/(api|ws)(\/|$)/.test(url.pathname)) {
      return env.ASSETS.fetch(request)
    }

    if (env.CF_ACCESS_CLIENT_ID && env.CF_ACCESS_CLIENT_SECRET) {
      const origin = new URL(env.RESEARCH_ORIGIN)
      origin.pathname = url.pathname
      origin.search = url.search

      const upstream = new Request(origin, request)
      upstream.headers.delete('host')
      upstream.headers.set('CF-Access-Client-Id', env.CF_ACCESS_CLIENT_ID)
      upstream.headers.set('CF-Access-Client-Secret', env.CF_ACCESS_CLIENT_SECRET)

      try {
        const response = await fetch(upstream, { redirect: 'manual', cache: 'no-store' })
        if (response.webSocket) return response

        if (![502, 504, 530].includes(response.status)) {
          const result = new Response(response.body, response)
          result.headers.set('Cache-Control', 'private, no-store')
          result.headers.delete('CF-Access-Token')
          const cookies = result.headers.getSetCookie()
          result.headers.delete('Set-Cookie')
          for (const cookie of cookies) {
            if (!/^CF_Authorization=/i.test(cookie)) result.headers.append('Set-Cookie', cookie)
          }
          return result
        }
      } catch (error) {
        console.error('Research backend connection failed', error.name)
      }
    }

    return Response.json({ detail: '研报服务暂时不可用，请稍后重试。' }, {
      status: 503,
      headers: { 'Cache-Control': 'no-store' },
    })
  },
}
