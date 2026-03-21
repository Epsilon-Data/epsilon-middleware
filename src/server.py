"""
HTTP Server for Epsilon Middleware
Run locally for development, or deploy to production
"""
import os
import json
import logging
from flask import Flask, request, jsonify

from src.handler import handler

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = Flask(__name__)


@app.route('/health', methods=['GET'])
def health_check():
    """Health check endpoint"""
    return jsonify({'status': 'healthy', 'service': 'epsilon-middleware'})


@app.route('/fetch-csv', methods=['POST'])
def fetch_csv():
    """
    Fetch CSV endpoint - calls the Lambda handler

    Expected JSON body:
    {
        "dataset_id": "...",
        "archetype_id": "...",
        "public_key": "..."
    }
    """
    try:
        # Get JSON body
        body = request.get_json()

        if not body:
            return jsonify({
                'success': False,
                'error': 'Missing JSON body'
            }), 400

        logger.info(f"Received request: dataset_id={body.get('dataset_id')}, archetype_id={body.get('archetype_id')}")

        # Call the Lambda handler
        event = {
            'dataset_id': body.get('dataset_id'),
            'archetype_id': body.get('archetype_id'),
            'public_key': body.get('public_key', ''),
        }

        result = handler(event, None)

        # Parse handler response
        status_code = result.get('statusCode', 500)
        response_body = result.get('body', '')

        # Return response
        if status_code >= 400:
            return jsonify({
                'success': False,
                'error': response_body if isinstance(response_body, str) else json.dumps(response_body)
            }), status_code

        # Success - return handler's body directly (already has success, csv, metadata)
        if isinstance(response_body, str):
            return app.response_class(response=response_body, status=200, mimetype='application/json')
        return jsonify(response_body)

    except Exception as e:
        logger.error(f"Error processing request: {e}", exc_info=True)
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


def main():
    """Run the server"""
    host = os.getenv('MIDDLEWARE_HOST', '0.0.0.0')
    port = int(os.getenv('MIDDLEWARE_PORT', '8001'))
    debug = os.getenv('MIDDLEWARE_DEBUG', 'false').lower() == 'true'

    logger.info(f"Starting Epsilon Middleware Server on {host}:{port}")
    app.run(host=host, port=port, debug=debug)


if __name__ == '__main__':
    main()
