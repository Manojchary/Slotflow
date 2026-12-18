// CloudFront runs this before it looks for a file in the website's bucket.
function handler(event) {
  var request = event.request
  var lastPart = request.uri.split('/').pop()
  if (!lastPart.includes('.')) {
    request.uri = '/index.html'
  }
  return request
}
