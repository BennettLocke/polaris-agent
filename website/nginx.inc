# Add inside the existing AI website's server block, before location /.
location ~ ^/api/polaris(-agent)?/ {
    client_max_body_size 8k;
    proxy_pass http://127.0.0.1:18746;
    proxy_set_header Host $host;
    proxy_set_header X-Forwarded-Proto $scheme;
    proxy_read_timeout 12s;
    proxy_connect_timeout 2s;
    proxy_next_upstream off;
}
