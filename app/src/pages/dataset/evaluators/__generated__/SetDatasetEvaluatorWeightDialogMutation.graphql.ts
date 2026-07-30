/**
 * @generated SignedSource<<9b8ac64b0c6616f6b41540194a7743dc>>
 * @lightSyntaxTransform
 */

/* tslint:disable */
/* eslint-disable */
// @ts-nocheck

import { ConcreteRequest } from 'relay-runtime';
export type SetDatasetEvaluatorWeightInput = {
  datasetEvaluatorId: string;
  weight?: number | null;
};
export type SetDatasetEvaluatorWeightDialogMutation$variables = {
  input: SetDatasetEvaluatorWeightInput;
};
export type SetDatasetEvaluatorWeightDialogMutation$data = {
  readonly setDatasetEvaluatorWeight: {
    readonly evaluator: {
      readonly id: string;
      readonly weight: number | null;
    };
  };
};
export type SetDatasetEvaluatorWeightDialogMutation = {
  response: SetDatasetEvaluatorWeightDialogMutation$data;
  variables: SetDatasetEvaluatorWeightDialogMutation$variables;
};

const node: ConcreteRequest = (function(){
var v0 = [
  {
    "defaultValue": null,
    "kind": "LocalArgument",
    "name": "input"
  }
],
v1 = [
  {
    "alias": null,
    "args": [
      {
        "kind": "Variable",
        "name": "input",
        "variableName": "input"
      }
    ],
    "concreteType": "SetDatasetEvaluatorWeightPayload",
    "kind": "LinkedField",
    "name": "setDatasetEvaluatorWeight",
    "plural": false,
    "selections": [
      {
        "alias": null,
        "args": null,
        "concreteType": "DatasetEvaluator",
        "kind": "LinkedField",
        "name": "evaluator",
        "plural": false,
        "selections": [
          {
            "alias": null,
            "args": null,
            "kind": "ScalarField",
            "name": "id",
            "storageKey": null
          },
          {
            "alias": null,
            "args": null,
            "kind": "ScalarField",
            "name": "weight",
            "storageKey": null
          }
        ],
        "storageKey": null
      }
    ],
    "storageKey": null
  }
];
return {
  "fragment": {
    "argumentDefinitions": (v0/*:: as any*/),
    "kind": "Fragment",
    "metadata": null,
    "name": "SetDatasetEvaluatorWeightDialogMutation",
    "selections": (v1/*:: as any*/),
    "type": "Mutation",
    "abstractKey": null
  },
  "kind": "Request",
  "operation": {
    "argumentDefinitions": (v0/*:: as any*/),
    "kind": "Operation",
    "name": "SetDatasetEvaluatorWeightDialogMutation",
    "selections": (v1/*:: as any*/)
  },
  "params": {
    "cacheID": "7e7c78c6f3989758f477125dc63af41e",
    "id": null,
    "metadata": {},
    "name": "SetDatasetEvaluatorWeightDialogMutation",
    "operationKind": "mutation",
    "text": "mutation SetDatasetEvaluatorWeightDialogMutation(\n  $input: SetDatasetEvaluatorWeightInput!\n) {\n  setDatasetEvaluatorWeight(input: $input) {\n    evaluator {\n      id\n      weight\n    }\n  }\n}\n"
  }
};
})();

(node as any).hash = "8d659034a1d847cc5394990fe1c693a4";

export default node;
