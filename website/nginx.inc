# Add inside the existing AI website's server block, before location /.
# Global staff list saves (learning35/staff35/group25) may be up to 512 KiB.
# console.py still limits every other purchase op to 8 KiB.
location = /api/polaris/purchase {
    client_max_body_size 512k;
    proxy_pass http://127.0.0.1:18746;
    proxy_set_header Host $host;
    proxy_set_header X-Forwarded-Proto $scheme;
    proxy_read_timeout 12s;
    proxy_connect_timeout 2s;
    proxy_next_upstream off;
}

location ~ ^/api/polaris(-agent)?/ {
    client_max_body_size 8k;
    proxy_pass http://127.0.0.1:18746;
    proxy_set_header Host $host;
    proxy_set_header X-Forwarded-Proto $scheme;
    proxy_read_timeout 12s;
    proxy_connect_timeout 2s;
    proxy_next_upstream off;
}
