export default {
  async fetch(request, env) {
    const url = new URL(request.url)
    if (!/^\/(api|ws)(\/|$)/.test(url.pathname)) {
      return env.ASSETS.fetch(request)
    }

    if (env.APP_PROXY_TOKEN) {
      const origin = new URL(env.RESEARCH_FUNNEL_ORIGIN || env.RESEARCH_ORIGIN)
      origin.pathname = url.pathname
      origin.search = url.search

      const upstream = new Request(origin, request)
      upstream.headers.delete('host')
      upstream.headers.set('X-Research-Proxy-Token', env.APP_PROXY_TOKEN)

      try {
        const response = await fetch(upstream, { redirect: 'manual', cache: 'no-store' })
        if (response.webSocket) return response

        if (![502, 504, 530].includes(response.status)) {
          const result = new Response(response.body, response)
          result.headers.set('Cache-Control', 'private, no-store')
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
