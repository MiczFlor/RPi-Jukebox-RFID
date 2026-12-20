/**
  \file pbc.c

    MIT License

    Copyright (C) 2021 Arne Pagel

    Permission is hereby granted, free of charge, to any person obtaining a copy
    of this software and associated documentation files (the "Software"), to deal
    in the Software without restriction, including without limitation the rights
    to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
    copies of the Software, and to permit persons to whom the Software is
    furnished to do so, subject to the following conditions:

    The above copyright notice and this permission notice shall be included in all
    copies or substantial portions of the Software.

    THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
    IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
    FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
    AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
    LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
    OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
    SOFTWARE.
*/

/*

    pbc -> PhonieBox Command line interface

    Sends an RPC request to the HTTP RPC endpoint of the Jukebox API
    (POST /api/v1/rpc) and prints the response.

    No dependencies besides the C standard and POSIX socket libraries.

    how to compile:
    gcc pbc.c -o pbc -Wall

*/

#include <ctype.h>
#include <getopt.h>
#include <netdb.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#include <sys/socket.h>
#include <sys/time.h>
#include <sys/types.h>
#include <unistd.h>

#define MAX_STRLEN 256
#define MAX_REQEST_STRLEN  (MAX_STRLEN * 16)
#define MAX_HTTP_STRLEN  (MAX_REQEST_STRLEN * 2)
#define MAX_PARAMS 16
#define DEFAULT_ADDRESS "http://localhost:5556/api/v1/rpc"
#define TIMEOUT_SECONDS 10
int g_verbose = 0;

typedef struct
{
    char object [MAX_STRLEN];
    char package [MAX_STRLEN];
    char method [MAX_STRLEN];
    char params [MAX_PARAMS][MAX_STRLEN];
    int num_params;
    char address [MAX_STRLEN];
} t_request;

typedef struct
{
    char host [MAX_STRLEN];
    char port [MAX_STRLEN];
    char path [MAX_STRLEN];
} t_url;


/**
   splits an address like http://host:port/path into its parts
   returns 0 on success
*/
int parse_url(const char * address, t_url * url)
{
    const char * prefix = "http://";
    const char * host_start;
    const char * host_end;
    const char * path_start;
    size_t host_len;

    if (strncmp(address, prefix, strlen(prefix)) != 0)
    {
        fprintf(stderr, "Unsupported address '%s': expected an URL like %s\n", address, DEFAULT_ADDRESS);
        return -1;
    }

    host_start = address + strlen(prefix);
    path_start = strchr(host_start, '/');
    if (path_start == NULL) path_start = host_start + strlen(host_start);

    host_end = memchr(host_start, ':', path_start - host_start);
    if (host_end != NULL)
    {
        snprintf(url->port, MAX_STRLEN, "%.*s", (int)(path_start - host_end - 1), host_end + 1);
    }
    else
    {
        host_end = path_start;
        snprintf(url->port, MAX_STRLEN, "80");
    }

    host_len = host_end - host_start;
    if (host_len == 0 || host_len >= MAX_STRLEN || strlen(url->port) == 0)
    {
        fprintf(stderr, "Invalid address '%s'\n", address);
        return -1;
    }
    snprintf(url->host, MAX_STRLEN, "%.*s", (int)host_len, host_start);
    snprintf(url->path, MAX_STRLEN, "%s", (*path_start == '\0') ? "/" : path_start);
    return 0;
}


int connect_to_host(t_url * url)
{
    struct addrinfo hints;
    struct addrinfo * result;
    struct addrinfo * rp;
    struct timeval timeout = {TIMEOUT_SECONDS, 0};
    int sock = -1;

    memset(&hints, 0, sizeof(hints));
    hints.ai_family = AF_UNSPEC;
    hints.ai_socktype = SOCK_STREAM;

    if (getaddrinfo(url->host, url->port, &hints, &result) != 0)
    {
        printf("Could not resolve host %s\n", url->host);
        return -1;
    }

    for (rp = result; rp != NULL; rp = rp->ai_next)
    {
        sock = socket(rp->ai_family, rp->ai_socktype, rp->ai_protocol);
        if (sock == -1) continue;
        setsockopt(sock, SOL_SOCKET, SO_RCVTIMEO, &timeout, sizeof(timeout));
        setsockopt(sock, SOL_SOCKET, SO_SNDTIMEO, &timeout, sizeof(timeout));
        if (connect(sock, rp->ai_addr, rp->ai_addrlen) == 0) break;
        close(sock);
        sock = -1;
    }
    freeaddrinfo(result);

    if (sock == -1) printf("Could not connect to %s:%s\n", url->host, url->port);
    return sock;
}


int send_all(int sock, const char * data, size_t len)
{
    ssize_t sent;

    while (len > 0)
    {
        sent = send(sock, data, len, 0);
        if (sent <= 0) return -1;
        data += sent;
        len -= sent;
    }
    return 0;
}


int send_http_request_and_wait_response(char * request, int request_len, char * response, int max_response_len, char * address)
{
    char http_request[MAX_HTTP_STRLEN];
    char http_response[MAX_HTTP_STRLEN];
    char * body;
    int http_request_len;
    int received = 0;
    int status = 0;
    int sock;
    ssize_t n;
    t_url url;

    if (parse_url(address, &url) != 0) return -1;

    sock = connect_to_host(&url);
    if (sock == -1) return -1;

    if (g_verbose) printf("connected to: %s\n", address);

    // HTTP/1.0 with Connection: close -> the server ends the response by closing the connection
    http_request_len = snprintf(http_request, MAX_HTTP_STRLEN,
        "POST %s HTTP/1.0\r\n"
        "Host: %s:%s\r\n"
        "Content-Type: application/json\r\n"
        "Content-Length: %d\r\n"
        "Connection: close\r\n"
        "\r\n"
        "%s",
        url.path, url.host, url.port, request_len, request);

    if (http_request_len >= MAX_HTTP_STRLEN || send_all(sock, http_request, http_request_len) != 0)
    {
        if (g_verbose) printf("sending request failed\n");
        close(sock);
        return -1;
    }

    while (received < MAX_HTTP_STRLEN - 1)
    {
        n = recv(sock, http_response + received, MAX_HTTP_STRLEN - 1 - received, 0);
        if (n <= 0) break;
        received += n;
    }
    close(sock);
    http_response[received] = '\0';

    body = strstr(http_response, "\r\n\r\n");
    if (body == NULL || sscanf(http_response, "HTTP/%*s %d", &status) != 1)
    {
        printf("Received no valid HTTP response (%d Bytes)\n", received);
        return -1;
    }
    body += 4;

    snprintf(response, max_response_len, "%s", body);
    if (status != 200)
    {
        printf("HTTP status %d: %s\n", status, response);
        return -1;
    }

    printf ("Received %s (%d Bytes)\n", response, (int)strlen(response));
    return 0;
}


void * connect_and_send_request(t_request * tr)
{
    char json_request[MAX_REQEST_STRLEN];
    char json_response[MAX_REQEST_STRLEN];
    char kwargs[MAX_STRLEN * 8];
    size_t json_len;
    int n;

    if (tr->num_params > 0)
    {
        sprintf(kwargs, "\"kwargs\":{");

        for (n = 0;n < tr->num_params;)
        {
            strcat(kwargs,tr->params[n]);
            n++;
            if (n < tr->num_params) strcat(kwargs,",");
        }

        strcat(kwargs,"},");

    }
    else sprintf(kwargs, "\"kwargs\":{},");

    snprintf(json_request,MAX_REQEST_STRLEN,"{\"package\": \"%s\", \"plugin\": \"%s\", \"method\": \"%s\", %s\"id\":%d}",tr->package,tr->object,tr->method,kwargs,123);
    json_len = strlen(json_request);

    if (g_verbose) printf("Sending Request (%zu Bytes):\n%s\n",json_len,json_request);

    send_http_request_and_wait_response(json_request,json_len,json_response,MAX_REQEST_STRLEN,tr->address);

    return 0;
}

int check_and_map_parameters_to_json(char * arg, t_request * tr)
{
    char * name;
    char * value;
    char * fmt;
    int ret = 0;
    if (strchr(arg, ':') != NULL)
    {
        name = strtok(arg, ":");
        value = strtok(NULL, ":");
        fmt = (isdigit(*value)||*value=='-') ? "\"%s\":%s"  : "\"%s\":\"%s\"";
        snprintf (tr->params[tr->num_params++],MAX_STRLEN, fmt,name,value);
        ret = 1;
    }
    return (ret);
}


void usage(void)
{
    fprintf(stderr,"\npbc -> PhonieBox Command line interface\nusage: pbc -p package -o plugin -m method param_name:value\n\n");
    fprintf(stderr,"    -h this screen\n");
    fprintf(stderr,"    -p, --package package\n");
    fprintf(stderr,"    -o, --object plugin\n");
    fprintf(stderr,"    -m, --method method\n");
    fprintf(stderr,"    -a, --address   default=%s\n", DEFAULT_ADDRESS);
    fprintf(stderr,"    -v verbose\n");

    fprintf(stderr,"last change %s\n\n",__DATE__);
    exit (1);
}

/**
   returns the index of the first argument that is not an option; i.e.
   does not start with a dash or a slash
*/
int HandleOptions(int argc,char *argv[], t_request * tr)
{
  int c;
  snprintf(tr->address, MAX_STRLEN, "%s", DEFAULT_ADDRESS);

  const struct option long_options[] =
  {
    /* These options set a flag. */
    //{"verbose", no_argument,       &verbose_flag, 1},
    //{"brief",   no_argument,       &verbose_flag, 0},
    /* These options don't set a flag.
    We distinguish them by their indices. */
    {"help",        no_argument,       0, 'h'},
    {"package",     required_argument, 0, 'p'},
    {"object",      required_argument, 0, 'o'},
    {"method",      required_argument, 0, 'm'},
    {"address",     required_argument, 0, 'a'},
    {0, 0, 0, 0}
  };

  const char short_options[] = {"o:m:p:a:?hv"};

  while (1)
  {
    int option_index = 0;     // getopt_long stores the option index here.

    c = getopt_long (argc, argv,short_options,long_options, &option_index);

    // Detect the end of the options.
    if (c == -1) break;

    switch (c)
    {
      case '?':
      case 'h':
        usage();
        puts ("option -a\n");
        break;
      case 'p':
        strncpy (tr->package,optarg,MAX_STRLEN);
        break;
      case 'o':
        strncpy (tr->object,optarg,MAX_STRLEN);
        break;

      case 'm':
        strncpy (tr->method,optarg,MAX_STRLEN);
        break;

      case 'v':
        g_verbose = '1';
        break;

      case 'a':
        strncpy (tr->address,optarg,MAX_STRLEN);
        break;

      default:
        usage();
        abort ();
    }
  }

  /* treat remaining command line arguments (not options). */
  if (optind < argc)
  {
    while (optind < argc)
    {
        check_and_map_parameters_to_json(argv[optind++], tr);
    }
  }

  return (1);
}

int main(int argc,char *argv[])
{
    t_request tr;

    bzero(&tr, sizeof(t_request));

    HandleOptions(argc,argv,&tr);
    connect_and_send_request(&tr);

    return 0;
}
