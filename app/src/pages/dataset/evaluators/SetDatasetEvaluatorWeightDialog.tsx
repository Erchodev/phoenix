import { startTransition, useCallback, useState } from "react";
import { graphql, useMutation } from "react-relay";

import {
  Button,
  Dialog,
  FieldError,
  Flex,
  Input,
  Label,
  Modal,
  ModalOverlay,
  NumberField,
  Text,
  View,
} from "@phoenix/components";
import {
  DialogCloseButton,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogTitleExtra,
} from "@phoenix/components/core/dialog";
import { useNotifySuccess } from "@phoenix/contexts";
import { getErrorMessagesFromRelayMutationError } from "@phoenix/utils/errorUtils";

import type { SetDatasetEvaluatorWeightDialogMutation } from "./__generated__/SetDatasetEvaluatorWeightDialogMutation.graphql";

export type SetDatasetEvaluatorWeightDialogProps = {
  datasetEvaluatorId: string;
  evaluatorName: string;
  currentWeight: number | null;
  isOpen?: boolean;
  onOpenChange?: (isOpen: boolean) => void;
};

export function SetDatasetEvaluatorWeightDialog({
  datasetEvaluatorId,
  evaluatorName,
  currentWeight,
  isOpen,
  onOpenChange,
}: SetDatasetEvaluatorWeightDialogProps) {
  const notifySuccess = useNotifySuccess();
  const [weight, setWeight] = useState<number | null>(currentWeight);
  const [error, setError] = useState<string | null>(null);

  const [commitSetWeight, isCommitting] =
    useMutation<SetDatasetEvaluatorWeightDialogMutation>(graphql`
      mutation SetDatasetEvaluatorWeightDialogMutation(
        $input: SetDatasetEvaluatorWeightInput!
      ) {
        setDatasetEvaluatorWeight(input: $input) {
          evaluator {
            id
            weight
          }
        }
      }
    `);

  const handleSave = useCallback(() => {
    setError(null);
    startTransition(() => {
      commitSetWeight({
        variables: {
          input: { datasetEvaluatorId, weight: weight ?? null },
        },
        onCompleted: () => {
          notifySuccess({
            title: "Weight updated",
            message: `"${evaluatorName}" weight updated.`,
          });
          onOpenChange?.(false);
        },
        onError: (mutationError) => {
          const formatted =
            getErrorMessagesFromRelayMutationError(mutationError);
          setError(formatted?.[0] ?? mutationError.message);
        },
      });
    });
  }, [
    commitSetWeight,
    datasetEvaluatorId,
    weight,
    evaluatorName,
    notifySuccess,
    onOpenChange,
  ]);

  return (
    <ModalOverlay isOpen={isOpen} onOpenChange={onOpenChange}>
      <Modal size="S">
        <Dialog>
          <DialogContent>
            <DialogHeader>
              <DialogTitle>Set Rating Weight</DialogTitle>
              <DialogTitleExtra>
                <DialogCloseButton />
              </DialogTitleExtra>
            </DialogHeader>
            <View padding="size-200">
              <Flex direction="column" gap="size-100">
                {error && <Text color="danger">{error}</Text>}
                <Text size="S" color="text-700">
                  {`How much "${evaluatorName}" counts toward this dataset's weighted rating. Leave blank to exclude it.`}
                </Text>
                <NumberField
                  value={weight ?? undefined}
                  minValue={0}
                  onChange={(value) =>
                    setWeight(Number.isNaN(value) ? null : value)
                  }
                >
                  <Label>Weight</Label>
                  <Input />
                  <FieldError />
                </NumberField>
              </Flex>
            </View>
            <View
              paddingEnd="size-200"
              paddingTop="size-100"
              paddingBottom="size-100"
              borderTopColor="default"
              borderTopWidth="thin"
            >
              <Flex direction="row" justifyContent="end" gap="size-100">
                <Button size="S" onPress={() => onOpenChange?.(false)}>
                  Cancel
                </Button>
                <Button
                  variant="primary"
                  size="S"
                  onPress={handleSave}
                  isDisabled={isCommitting}
                >
                  Save
                </Button>
              </Flex>
            </View>
          </DialogContent>
        </Dialog>
      </Modal>
    </ModalOverlay>
  );
}
