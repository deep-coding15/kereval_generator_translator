import type {TranslatorConstraints} from '../types/translator';

export const DEMO_GHERKIN = `@P1
@SCEN-ITEM-001
Scenario: Retrieve existing items
  Given the target base URL is configured
  When I send a GET request to "/items"
  Then the HTTP status should be 200`;

export const DEMO_OPENAPI_YAML = `openapi: 3.0.3
info:
  title: Items API
  version: 1.0.0

paths:
  /items:
    get:
      operationId: getItems
      responses:
        "200":
          description: Successful response
          content:
            application/json:
              schema:
                type: array
                items:
                  type: object
                  required:
                    - id
                    - name
                  properties:
                    id:
                      type: integer
                    name:
                      type: string`;

export const DEFAULT_CONSTRAINTS: TranslatorConstraints = {
  baseUrlVar: '${baseUrl}',
  strictMode: true,
  allowSchemaCheck: false,
  customRules: '',
  modelId: '',
};
